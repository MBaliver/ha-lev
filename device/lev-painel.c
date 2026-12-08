/*
 * lev-painel: the Saraiva Lev as a Home Assistant e-ink frame.
 *
 * One process, one loop: bring Wi-Fi up, report to Home Assistant, download the
 * frame it points at, put it on the panel, bring Wi-Fi down, set the RTC alarm and
 * suspend to RAM. See docs/PROTOCOL.md for the conversation with Home Assistant.
 *
 * Files, all on the FAT partition so they can be edited over USB:
 *   /mnt/fat/lev.txt        ssid=, psk=, ha=http://host:8123   (required)
 *   /mnt/fat/lev/token      device token, written after pairing
 *   /mnt/fat/lev/log.txt    a short log, rotated
 *
 * Exit status tells the boordr shim what to do next: see EXIT_* below.
 *
 * Usage: lev-painel            run the frame
 *        lev-painel show FILE  put a raw frame (gray8, panel size) on screen, then exit
 *        lev-painel test       draw a test pattern, then exit
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/fb.h>
#include <linux/input.h>
#include <linux/rtc.h>
#include <netdb.h>
#include <netinet/in.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#define VERSION "0.1.1"

#define CONF_FILE "/mnt/fat/lev.txt"
#define DATA_DIR "/mnt/fat/lev"
#define TOKEN_FILE DATA_DIR "/token"
#define LOG_FILE DATA_DIR "/log.txt"
#define SHOWN_FILE DATA_DIR "/shown"
#define MODE_FILE "/tmp/lev-mode"
#define WIFI_SH "/mnt/fat/lev/wifi.sh"

/* Exit codes for the shim. */
#define EXIT_MODE 0     /* /tmp/lev-mode says what to do (usb, adb, stock, reboot) */
#define EXIT_FATAL 1    /* broken setup: the shim counts these and falls back to the stock reader */

/* Bookeen/Allwinner e-ink driver, from KOReader's framebuffer_mxcfb.lua. */
#define DISP_CMD_EINK_UPDATE 1026
#define DISP_CMD_EINK_GET_UPDATE_STATUS 1029
#define EINK_GC16_MODE 4
#define EINK_RECTANGLE_MODE 1024

#define DEFAULT_SLEEP 900
#define PAIR_POLL 5
#define PAIR_WINDOW 600 /* seconds awake showing a pairing code before napping */

static char cfg_ssid[128], cfg_psk[128], cfg_host[128], cfg_mac[32];
static int cfg_port = 8123;
static char token[128];

/* ------------------------------------------------------------------ log */

static void logf_(const char *fmt, ...)
{
    struct stat st;
    if (stat(LOG_FILE, &st) == 0 && st.st_size > 64 * 1024)
        rename(LOG_FILE, LOG_FILE ".1");
    FILE *f = fopen(LOG_FILE, "a");
    time_t now = time(NULL);
    char ts[32];
    strftime(ts, sizeof ts, "%Y-%m-%d %H:%M:%S", gmtime(&now));
    va_list ap;
    va_start(ap, fmt);
    fprintf(stderr, "[%s] ", ts);
    vfprintf(stderr, fmt, ap);
    fputc('\n', stderr);
    va_end(ap);
    if (f) {
        va_start(ap, fmt);
        fprintf(f, "[%s] ", ts);
        vfprintf(f, fmt, ap);
        fputc('\n', f);
        va_end(ap);
        fclose(f);
    }
}

/* ------------------------------------------------------------------ small file helpers */

static int read_file(const char *path, char *buf, size_t size)
{
    FILE *f = fopen(path, "r");
    if (!f) return -1;
    size_t n = fread(buf, 1, size - 1, f);
    fclose(f);
    buf[n] = 0;
    while (n && (buf[n - 1] == '\n' || buf[n - 1] == '\r' || buf[n - 1] == ' ')) buf[--n] = 0;
    return (int)n;
}

static int write_file(const char *path, const char *text)
{
    char tmp[256];
    snprintf(tmp, sizeof tmp, "%s.tmp", path);
    FILE *f = fopen(tmp, "w");
    if (!f) return -1;
    fputs(text, f);
    fflush(f);
    fsync(fileno(f));
    fclose(f);
    return rename(tmp, path);
}

static int read_int(const char *path, int fallback)
{
    char buf[32];
    return read_file(path, buf, sizeof buf) > 0 ? atoi(buf) : fallback;
}

/* ------------------------------------------------------------------ config */

static int load_config(void)
{
    FILE *f = fopen(CONF_FILE, "r");
    if (!f) {
        logf_("missing %s", CONF_FILE);
        return -1;
    }
    char line[512];
    char ha[256] = "";
    while (fgets(line, sizeof line, f)) {
        line[strcspn(line, "\r\n")] = 0;
        char *eq = strchr(line, '=');
        if (!eq || line[0] == '#') continue;
        *eq = 0;
        const char *k = line, *v = eq + 1;
        if (!strcmp(k, "ssid")) snprintf(cfg_ssid, sizeof cfg_ssid, "%s", v);
        else if (!strcmp(k, "psk")) snprintf(cfg_psk, sizeof cfg_psk, "%s", v);
        else if (!strcmp(k, "ha")) snprintf(ha, sizeof ha, "%s", v);
    }
    fclose(f);
    /* ha=http://192.168.1.10:8123 (plain HTTP on the LAN) */
    const char *p = strstr(ha, "://");
    p = p ? p + 3 : ha;
    snprintf(cfg_host, sizeof cfg_host, "%s", p);
    char *slash = strchr(cfg_host, '/');
    if (slash) *slash = 0;
    char *colon = strchr(cfg_host, ':');
    if (colon) {
        *colon = 0;
        cfg_port = atoi(colon + 1);
    }
    if (!cfg_ssid[0] || !cfg_host[0]) {
        logf_("%s needs ssid= and ha=", CONF_FILE);
        return -1;
    }
    /* MAC from the factory nvram, as the stock firmware programs it into the radio. */
    FILE *n = popen("/sbin/nvram -e 2>/dev/null", "r");
    if (n) {
        char out[64] = "";
        if (fgets(out, sizeof out, n)) {
            char *e = strchr(out, '=');
            snprintf(cfg_mac, sizeof cfg_mac, "%s", e ? e + 1 : out);
            cfg_mac[strcspn(cfg_mac, "\r\n ")] = 0;
            for (char *c = cfg_mac; *c; c++) if (*c >= 'A' && *c <= 'F') *c += 32;
        }
        pclose(n);
    }
    if (strlen(cfg_mac) != 17) {
        logf_("cannot read the MAC from nvram");
        return -1;
    }
    return 0;
}

/* ------------------------------------------------------------------ panel */

static int fb_fd = -1, disp_fd = -1;
static uint8_t *fb_mem;
static struct fb_var_screeninfo vinfo;
static struct fb_fix_screeninfo finfo;
static size_t fb_len;

static int fb_open(void)
{
    if (fb_fd >= 0) return 0;
    fb_fd = open("/dev/fb0", O_RDWR);
    disp_fd = open("/dev/disp", O_RDWR);
    if (fb_fd < 0 || disp_fd < 0) return -1;
    if (ioctl(fb_fd, FBIOGET_VSCREENINFO, &vinfo) || ioctl(fb_fd, FBIOGET_FSCREENINFO, &finfo)) return -1;
    fb_len = (size_t)finfo.line_length * vinfo.yres_virtual;
    fb_mem = mmap(NULL, fb_len, PROT_READ | PROT_WRITE, MAP_SHARED, fb_fd, 0);
    if (fb_mem == MAP_FAILED) return -1;
    logf_("fb %ux%u (virtual %ux%u, yoffset %u) %u bpp, stride %u", vinfo.xres, vinfo.yres,
          vinfo.xres_virtual, vinfo.yres_virtual, vinfo.yoffset, vinfo.bits_per_pixel, finfo.line_length);
    return 0;
}

static uint8_t *fb_page(void) { return fb_mem + (size_t)vinfo.yoffset * finfo.line_length; }

static void eink_wait(void)
{
    uint32_t upd[8] = {0};
    for (int waited = 0; waited < 3000; waited += 10) {
        if (ioctl(disp_fd, DISP_CMD_EINK_GET_UPDATE_STATUS, upd) <= 0) return;
        usleep(10000);
    }
}

/* Full GC16 refresh of the whole panel: the flashing, ghost-free update. */
static void eink_refresh(void)
{
    uint32_t upd[8] = {0};
    upd[0] = 0;
    upd[1] = (uint32_t)fb_fd;
    upd[2] = EINK_GC16_MODE | EINK_RECTANGLE_MODE;
    upd[4] = 0;                  /* x_start */
    upd[5] = vinfo.xres;         /* x_end */
    upd[6] = 0;                  /* y_start */
    upd[7] = vinfo.yres;         /* y_end */
    eink_wait();
    if (ioctl(disp_fd, DISP_CMD_EINK_UPDATE, upd) < 0) {
        logf_("eink update failed: %s", strerror(errno));
        return;
    }
    eink_wait();
}

/* Copy a gray8 picture of w x h (panel orientation) onto the screen. */
static void blit_gray8(const uint8_t *px, int w, int h)
{
    uint8_t *dst = fb_page();
    int rows = h < (int)vinfo.yres ? h : (int)vinfo.yres;
    int cols = w < (int)vinfo.xres ? w : (int)vinfo.xres;
    for (int y = 0; y < rows; y++) memcpy(dst + (size_t)y * finfo.line_length, px + (size_t)y * w, cols);
}

static void fill(uint8_t v)
{
    uint8_t *dst = fb_page();
    for (unsigned y = 0; y < vinfo.yres; y++) memset(dst + (size_t)y * finfo.line_length, v, vinfo.xres);
}

/* Portrait coordinates (Lev held upright): the panel's native top-left is the upright top-right. */
static void rect(int x, int y, int w, int h, uint8_t v);
static void prect(int x, int y, int w, int h, uint8_t v)
{
    int W = (int)vinfo.yres; /* upright width: 758 */
    rect(y, W - x - w, h, w, v);
}

static void rect(int x, int y, int w, int h, uint8_t v)
{
    uint8_t *dst = fb_page();
    for (int j = y; j < y + h; j++) {
        if (j < 0 || j >= (int)vinfo.yres) continue;
        for (int i = x; i < x + w; i++)
            if (i >= 0 && i < (int)vinfo.xres) dst[(size_t)j * finfo.line_length + i] = v;
    }
}

/*
 * Pairing screen without any font: the code as big seven-segment digits.
 * Drawn upright (portrait).
 */
static const uint8_t SEGMENTS[10] = {0x3f, 0x06, 0x5b, 0x4f, 0x66, 0x6d, 0x7d, 0x07, 0x7f, 0x6f};

static void draw_digit(int x, int y, int w, int h, int t, int d)
{
    uint8_t s = SEGMENTS[d];
    int m = h / 2;
    if (s & 0x01) prect(x, y, w, t, 0);             /* a: top */
    if (s & 0x02) prect(x + w - t, y, t, m, 0);     /* b: top right */
    if (s & 0x04) prect(x + w - t, y + m, t, m, 0); /* c: bottom right */
    if (s & 0x08) prect(x, y + h - t, w, t, 0);     /* d: bottom */
    if (s & 0x10) prect(x, y + m, t, m, 0);         /* e: bottom left */
    if (s & 0x20) prect(x, y, t, m, 0);             /* f: top left */
    if (s & 0x40) prect(x, y + m - t / 2, w, t, 0); /* g: middle */
}

static void show_code(const char *code, int problem)
{
    if (fb_open()) return;
    fill(255);
    int n = (int)strlen(code);
    int dw = 90, dh = 170, t = 18, gap = 22;
    int total = n * dw + (n - 1) * gap;
    int x = ((int)vinfo.yres - total) / 2, y = ((int)vinfo.xres - dh) / 2;
    for (int i = 0; i < n; i++) draw_digit(x + i * (dw + gap), y, dw, dh, t, code[i] - '0');
    /* A bar under the code; dashed when Home Assistant cannot be reached yet. */
    for (int i = 0; i < total; i += problem ? 60 : total)
        prect(x + i, y + dh + 60, problem ? 30 : total, 8, 0);
    eink_refresh();
}

/* ------------------------------------------------------------------ HTTP */

/*
 * One request, HTTP/1.0, Connection: close. The body is read into *out (malloc'd).
 * Returns the status code, or -1 when Home Assistant cannot be reached.
 */
static int http(const char *method, const char *path, const char *body, char **out, size_t *out_len)
{
    *out = NULL;
    if (out_len) *out_len = 0;
    /* A plain IPv4 address in lev.txt: no resolver needed (this binary is static). */
    struct sockaddr_in sa = {.sin_family = AF_INET, .sin_port = htons((uint16_t)cfg_port)};
    if (!inet_aton(cfg_host, &sa.sin_addr)) {
        struct hostent *he = gethostbyname(cfg_host);
        if (!he) return -1;
        memcpy(&sa.sin_addr, he->h_addr_list[0], sizeof sa.sin_addr);
    }
    int s = socket(AF_INET, SOCK_STREAM, 0);
    struct timeval tv = {.tv_sec = 20};
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
    if (connect(s, (struct sockaddr *)&sa, sizeof sa)) {
        close(s);
        return -1;
    }

    char head[1024];
    int hl = snprintf(head, sizeof head,
                      "%s %s HTTP/1.0\r\nHost: %s:%d\r\nUser-Agent: lev-painel/" VERSION "\r\n"
                      "Connection: close\r\n%s%s%s",
                      method, path, cfg_host, cfg_port, token[0] ? "Authorization: Bearer " : "", token,
                      token[0] ? "\r\n" : "");
    if (body)
        hl += snprintf(head + hl, sizeof head - hl, "Content-Type: application/json\r\nContent-Length: %zu\r\n",
                       strlen(body));
    hl += snprintf(head + hl, sizeof head - hl, "\r\n");
    if (write(s, head, hl) != hl || (body && write(s, body, strlen(body)) != (ssize_t)strlen(body))) {
        close(s);
        return -1;
    }

    size_t cap = 64 * 1024, len = 0;
    char *buf = malloc(cap + 1);
    for (;;) {
        if (len == cap) {
            cap *= 2;
            buf = realloc(buf, cap + 1);
        }
        ssize_t r = read(s, buf + len, cap - len);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) break;
        len += (size_t)r;
    }
    close(s);
    buf[len] = 0;

    int status = -1;
    if (sscanf(buf, "HTTP/%*s %d", &status) != 1) {
        free(buf);
        return -1;
    }
    char *sep = strstr(buf, "\r\n\r\n");
    if (!sep) {
        free(buf);
        return -1;
    }
    size_t off = (size_t)(sep + 4 - buf);
    memmove(buf, buf + off, len - off + 1);
    *out = buf;
    if (out_len) *out_len = len - off;
    return status;
}

/* Values from a flat JSON object, enough for Home Assistant's answers. */
static int json_str(const char *json, const char *key, char *out, size_t size)
{
    char pat[64];
    snprintf(pat, sizeof pat, "\"%s\"", key);
    const char *p = strstr(json, pat);
    if (!p) return -1;
    p = strchr(p + strlen(pat), ':');
    if (!p) return -1;
    while (*++p == ' ') {}
    if (*p == '"') {
        p++;
        size_t i = 0;
        while (*p && *p != '"' && i + 1 < size) out[i++] = *p++;
        out[i] = 0;
    } else {
        size_t i = 0;
        while (*p && *p != ',' && *p != '}' && *p != ' ' && i + 1 < size) out[i++] = *p++;
        out[i] = 0;
    }
    return 0;
}

static long json_int(const char *json, const char *key, long fallback)
{
    char v[32];
    return json_str(json, key, v, sizeof v) ? fallback : atol(v);
}

/* ------------------------------------------------------------------ device readings */

static int battery(void) { return read_int("/sys/class/power_supply/battery/capacity", -1); }

static int charging(void)
{
    char s[32];
    return read_file("/sys/class/power_supply/battery/status", s, sizeof s) > 0 && !strcmp(s, "Charging");
}

/* Signal in dBm, 0 when unknown: the Realtek driver's own file, then wpa_supplicant,
 * then the wireless extensions (a percentage on this driver), then /proc/net/wireless. */
static int rssi(void)
{
    char line[256];
    int level = 0;
    /* The Realtek driver keeps the real RSSI here ("rssi:-45"). */
    FILE *p = fopen("/proc/net/rtl8188eu/wlan0/rx_signal", "r");
    if (p) {
        while (fgets(line, sizeof line, p))
            if (!strncmp(line, "rssi:", 5)) level = atoi(line + 5);
        fclose(p);
    }
    if (level < 0 && level > -120) return level;
    level = 0;
    p = popen("wpa_cli -p /var/run/wpa_supplicant -i wlan0 signal_poll 2>/dev/null", "r");
    if (p) {
        while (fgets(line, sizeof line, p))
            if (!strncmp(line, "RSSI=", 5)) level = atoi(line + 5);
        pclose(p);
    }
    if (level < 0 && level > -120) return level;
    level = 0;
    p = popen("iwconfig wlan0 2>/dev/null", "r");
    if (p) {
        while (fgets(line, sizeof line, p)) {
            char *q = strstr(line, "Signal level=");
            if (!q) continue;
            q += 13;
            int v = atoi(q);
            if (strstr(q, "dBm")) level = v;
            else if (strchr(q, '/') && v > 0) level = v / 2 - 100; /* x/100 quality, rough dBm */
        }
        pclose(p);
    }
    if (level < 0 && level > -120) return level;
    FILE *f = fopen("/proc/net/wireless", "r");
    if (!f) return 0;
    level = 0;
    while (fgets(line, sizeof line, f)) {
        float q, l;
        if (strstr(line, "wlan0:") && sscanf(strchr(line, ':') + 1, "%*s %f %f", &q, &l) == 2) level = (int)l;
    }
    fclose(f);
    if (level > 0) level -= 256;
    return level < 0 && level > -120 ? level : 0;
}

/* Power button held right now? (escape hatch to USB mode) */
static int power_held(void)
{
    int fd = open("/dev/input/event1", O_RDONLY | O_NONBLOCK);
    if (fd < 0) return 0;
    unsigned char keys[KEY_MAX / 8 + 1] = {0};
    ioctl(fd, EVIOCGKEY(sizeof keys), keys);
    close(fd);
    return (keys[KEY_POWER / 8] >> (KEY_POWER % 8)) & 1;
}

/* ------------------------------------------------------------------ Wi-Fi */

static int wifi(const char *what)
{
    char cmd[256];
    snprintf(cmd, sizeof cmd, "%s %s %s >>" LOG_FILE " 2>&1", WIFI_SH, what, cfg_mac);
    return system(cmd) == 0 ? 0 : -1;
}

static int wifi_up(void)
{
    char conf[512];
    snprintf(conf, sizeof conf,
             "ctrl_interface=/var/run/wpa_supplicant\nap_scan=1\nnetwork={\n ssid=\"%s\"\n %s%s%s\n}\n", cfg_ssid,
             cfg_psk[0] ? "psk=\"" : "key_mgmt=NONE", cfg_psk, cfg_psk[0] ? "\"" : "");
    write_file("/tmp/lev-wpa.conf", conf);
    return wifi("up");
}

/* ------------------------------------------------------------------ sleeping */

static void set_clock(long epoch)
{
    if (epoch <= 0) return;
    long drift = (long)time(NULL) - epoch;
    if (drift > 60 || drift < -60) {
        struct timeval tv = {.tv_sec = epoch};
        settimeofday(&tv, NULL);
        system("/sbin/hwclock -u -w >/dev/null 2>&1");
        logf_("clock was off by %ld s, set from Home Assistant", drift);
    }
}

/*
 * Suspend to RAM for about secs, woken by the RTC alarm (or the power button).
 * The AXP RTC alarm ignores seconds, so the alarm goes on the next whole minute.
 */
static void sleep_for(int secs)
{
    if (secs < 60) secs = 60;
    sync();
    int fd = open("/dev/rtc0", O_RDONLY);
    struct rtc_time now;
    if (fd < 0 || ioctl(fd, RTC_RD_TIME, &now)) {
        logf_("no RTC, sleeping awake for %d s", secs);
        if (fd >= 0) close(fd);
        sleep(secs);
        return;
    }
    struct tm tm = {.tm_sec = now.tm_sec, .tm_min = now.tm_min, .tm_hour = now.tm_hour,
                    .tm_mday = now.tm_mday, .tm_mon = now.tm_mon, .tm_year = now.tm_year};
    time_t target = timegm(&tm) + secs;
    target = (target + 59) / 60 * 60;
    struct tm *t = gmtime(&target);
    struct rtc_wkalrm alarm = {.enabled = 1};
    alarm.time.tm_sec = 0;
    alarm.time.tm_min = t->tm_min;
    alarm.time.tm_hour = t->tm_hour;
    alarm.time.tm_mday = t->tm_mday;
    alarm.time.tm_mon = t->tm_mon;
    alarm.time.tm_year = t->tm_year;
    if (ioctl(fd, RTC_WKALM_SET, &alarm)) {
        logf_("cannot set the RTC alarm (%s), sleeping awake", strerror(errno));
        close(fd);
        sleep(secs);
        return;
    }
    logf_("suspending for %d s", secs);
    int p = open("/sys/power/state", O_WRONLY);
    if (p < 0 || write(p, "mem", 3) != 3) {
        logf_("suspend refused (%s), sleeping awake", strerror(errno));
        sleep(secs);
    }
    if (p >= 0) close(p);
    alarm.enabled = 0;
    ioctl(fd, RTC_WKALM_SET, &alarm);
    close(fd);
}

/* ------------------------------------------------------------------ the conversation */

static void request_mode(const char *mode)
{
    logf_("Home Assistant asked for: %s", mode);
    write_file(MODE_FILE, mode);
}

/* Show the code and poll /api/lev/pair until Home Assistant hands over a token. */
static int pair(void)
{
    char code[8];
    srand((unsigned)time(NULL) ^ (unsigned)getpid());
    snprintf(code, sizeof code, "%06d", rand() % 1000000);
    logf_("pairing with code %s", code);
    int shown_problem = -1;
    for (int waited = 0; waited < PAIR_WINDOW; waited += PAIR_POLL) {
        char body[256];
        snprintf(body, sizeof body,
                 "{\"id\":\"%s\",\"code\":\"%s\",\"model\":\"CYBOY4F-SA\",\"version\":\"" VERSION "\"}", cfg_mac,
                 code);
        char *resp;
        token[0] = 0;
        int st = http("POST", "/api/lev/pair", body, &resp, NULL);
        int problem = !(st == 200 || st == 202);
        if (problem != shown_problem) {
            show_code(code, problem);
            shown_problem = problem;
        }
        if (st == 200 && resp && !json_str(resp, "token", token, sizeof token) && token[0]) {
            write_file(TOKEN_FILE, token);
            logf_("paired");
            free(resp);
            return 0;
        }
        if (st == 403) {
            logf_("Home Assistant ignores this Lev; not asking again until restarted");
            free(resp);
            return -2;
        }
        free(resp);
        sleep(PAIR_POLL);
    }
    return -1;
}

/* One check-in. Returns seconds to sleep, or -1 to pair, or -2 when a mode was requested. */
static int check_in(int *last_sleep)
{
    char body[512], sig[8] = "null";
    int r = rssi();
    if (r) snprintf(sig, sizeof sig, "%d", r);
    snprintf(body, sizeof body,
             "{\"battery\":%d,\"charging\":%s,\"rssi\":%s,\"version\":\"" VERSION
             "\",\"width\":758,\"height\":1024,\"format\":\"gray8\",\"rotate\":%d}",
             battery(), charging() ? "true" : "false", sig, read_int(DATA_DIR "/rotate", 270));
    char *resp;
    int st = http("POST", "/api/lev/wake", body, &resp, NULL);
    if (st == 401) {
        free(resp);
        logf_("token refused, pairing again");
        unlink(TOKEN_FILE);
        token[0] = 0;
        return -1;
    }
    if (st != 200 || !resp) {
        logf_("wake failed (status %d)", st);
        free(resp);
        return *last_sleep;
    }
    int sleep_s = (int)json_int(resp, "sleep", DEFAULT_SLEEP);
    *last_sleep = sleep_s;
    set_clock(json_int(resp, "time", 0));

    char action[16] = "none", frame[40] = "", url[96] = "", shown[40] = "";
    json_str(resp, "action", action, sizeof action);
    json_str(resp, "frame", frame, sizeof frame);
    json_str(resp, "frame_url", url, sizeof url);
    long size = json_int(resp, "frame_size", 0);
    int fw = (int)json_int(resp, "width", 758), fh = (int)json_int(resp, "height", 1024);
    int rot = (int)json_int(resp, "rotate", 0);
    char fmt[8] = "";
    json_str(resp, "format", fmt, sizeof fmt);
    free(resp);

    read_file(SHOWN_FILE, shown, sizeof shown);
    if (frame[0] && strcmp(frame, shown) && !strcmp(fmt, "gray8")) {
        char *px;
        size_t got;
        int fs = http("GET", url, NULL, &px, &got);
        if (fs == 200 && (long)got == size && !fb_open()) {
            /* Rotated by 90/270 the bytes are height x width. */
            int w = (rot == 90 || rot == 270) ? fh : fw, h = (rot == 90 || rot == 270) ? fw : fh;
            blit_gray8((uint8_t *)px, w, h);
            eink_refresh();
            write_file(SHOWN_FILE, frame);
            logf_("showing %s", frame);
        } else {
            logf_("frame download failed (status %d, %zu of %ld bytes)", fs, got, size);
        }
        free(px);
    }
    if (strcmp(action, "none")) {
        request_mode(action);
        return -2;
    }
    return sleep_s;
}

static int run(void)
{
    mkdir(DATA_DIR, 0755);
    if (load_config()) return EXIT_FATAL;
    logf_("lev-painel " VERSION " starting, MAC %s, Home Assistant %s:%d", cfg_mac, cfg_host, cfg_port);
    system("/bin/frontlight 255 >/dev/null 2>&1"); /* light off: 255 is off on this panel */
    read_file(TOKEN_FILE, token, sizeof token);

    int last_sleep = DEFAULT_SLEEP;
    for (;;) {
        if (power_held()) {
            logf_("power button held at wake: USB mode");
            request_mode("usb");
            return EXIT_MODE;
        }
        int next = last_sleep;
        if (wifi_up() == 0) {
            if (!token[0]) {
                int r = pair();
                if (r == -2) {
                    wifi("down");
                    for (;;) sleep_for(24 * 3600);
                }
                if (r == 0) continue; /* check in right away with the new token */
                next = DEFAULT_SLEEP;
            } else {
                int r = check_in(&last_sleep);
                if (r == -1) continue;
                if (r == -2) {
                    wifi("down");
                    return EXIT_MODE;
                }
                next = r;
            }
        } else {
            logf_("no Wi-Fi");
        }
        wifi("down");
        sleep_for(next);
    }
}

int main(int argc, char **argv)
{
    if (argc == 3 && !strcmp(argv[1], "show")) {
        if (fb_open()) return 1;
        FILE *f = fopen(argv[2], "rb");
        if (!f) return 1;
        size_t n = (size_t)vinfo.xres * vinfo.yres;
        uint8_t *px = calloc(1, n);
        fread(px, 1, n, f);
        fclose(f);
        blit_gray8(px, (int)vinfo.xres, (int)vinfo.yres);
        eink_refresh();
        return 0;
    }
    if (argc == 2 && !strcmp(argv[1], "test")) {
        mkdir(DATA_DIR, 0755);
        show_code("123456", 0);
        prect(0, 0, 60, 120, 0); /* marks the upright top-left corner */
        eink_refresh();
        return 0;
    }
    return run();
}
