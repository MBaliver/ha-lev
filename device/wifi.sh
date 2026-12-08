#!/bin/sh
# Wi-Fi for lev-painel on the Saraiva Lev (Realtek 8188eu).
#   wifi.sh up <mac>    load the radio, join the network in /tmp/lev-wpa.conf, get a lease
#   wifi.sh down        release everything and unload the radio (saves battery in suspend)
# Modelled on KOReader's Bookeen wlan.sh / obtain-ip.sh.
IFACE=wlan0
MODULE=/lib/modules/3.0.8+/8188eu.ko
CTRL=/var/run/wpa_supplicant

up() {
    mac="$1"
    if ! lsmod | grep -q '^8188eu '; then
        insmod "$MODULE" rtw_initmac="$mac" rtw_power_mgnt=0 || return 1
        sleep 1
    fi
    ifconfig "$IFACE" up || return 1
    if [ ! -e "$CTRL/$IFACE" ]; then
        wpa_supplicant -B -D wext -i "$IFACE" -c /tmp/lev-wpa.conf -C "$CTRL" || return 1
    fi
    t=0
    until wpa_cli -p "$CTRL" -i "$IFACE" status 2>/dev/null | grep -q '^wpa_state=COMPLETED'; do
        t=$((t + 1)); [ "$t" -ge 60 ] && { echo "wifi: did not associate"; return 1; }
        usleep 500000
    done
    host="lev-$(echo "$mac" | tr -d : | tail -c 5)"
    udhcpc -i "$IFACE" -s /usr/share/udhcpc/default.script -q -n -t 6 -T 3 -x hostname:"$host" >/dev/null 2>&1 \
        || { echo "wifi: no DHCP lease"; return 1; }
    return 0
}

down() {
    killall -TERM udhcpc 2>/dev/null
    wpa_cli -p "$CTRL" -i "$IFACE" terminate >/dev/null 2>&1
    ifconfig "$IFACE" down 2>/dev/null
    lsmod | grep -q '^8188eu ' && rmmod 8188eu
    return 0
}

case "$1" in
    up) up "$2" ;;
    down) down ;;
    *) echo "usage: $0 up <mac> | down"; exit 2 ;;
esac
