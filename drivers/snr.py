import time
import os
import tempfile
import scp

def escape_sed(text):
    return text.replace('\\', '\\\\').replace('&', '\\&').replace('|', '\\|')

def get_wan_interface(router_model):
    """Возвращает имя физического WAN-интерфейса для конкретной модели."""
    model_upper = router_model.upper()
    if "AX-2" in model_upper:
        return "eth1"
    if "AC-12" in model_upper:
        return "eth0.2"
    # Для AX-10, MD2 и остальных по умолчанию используем eth0
    return "eth0"

def disable_igmp(client, log):
    log("Отключение IGMP-прокси...")
    cmds = [
        "uci set igmpproxy.@igmpproxy[0].enable='0'",
        "uci set igmpproxy.@igmpproxy[0].respawn='0'",
        "uci commit igmpproxy",
        "/etc/init.d/igmpproxy stop",
        "/etc/init.d/igmpproxy disable",
        "rm -f /etc/rc.d/*igmpproxy*",
        "killall igmpproxy > /dev/null 2>&1"
    ]
    for cmd in cmds:
        client.exec_command(cmd)
    log("  IGMP-прокси успешно отключен.")

def enable_auto_update(client, log):
    log("Включение автообновления (по расписанию)...")
    cmds = [
        "uci set autoupdate.main.enable='1'",
        "uci commit autoupdate",
        "/etc/init.d/autoupdate enable",
        "/etc/init.d/autoupdate start"
    ]
    for cmd in cmds:
        client.exec_command(cmd)

def trigger_ubus_update(client, log=print):
    """Запускает обновление через встроенный демон fwupdate."""
    log("Запуск обновления через ubus (fwupdate)...")
    try:
        cmd = "ubus call fwupdate update '{\"force\":\"1\", \"timeout\": 300}' > /tmp/fw_update.log 2>&1 &"
        client.exec_command(cmd)
        log("  ✅ Команда отправлена. Роутер проверяет сервер обновлений.")
        return True
    except Exception as e:
        log(f"  [ОШИБКА] Не удалось запустить ubus update: {e}")
        return False

def configure_snr_router(client, router_model, pppoe_login, pppoe_password, wifi_ssid, wifi_password, enable_wan, reboot=True, log=print):
    wan_iface = get_wan_interface(router_model)
    log(f"Модель {router_model}, WAN-интерфейс: {wan_iface}")

    if "AC-12" in router_model.upper():
        wifi_file_2g = "/etc/wireless/mt7628/mt7628.dat"
        wifi_file_5g = "/etc/wireless/mt7663/mt7663.2.dat"
    else:
        wifi_file_2g = "/etc/wireless/mt7981/mt7981.dbdc.b0.dat"
        wifi_file_5g = "/etc/wireless/mt7981/mt7981.dbdc.b1.dat"

    log("Настройка PPPoE и Wi-Fi...")
    
    general_cmds = [
        "uci set network.wan.proto='none'",
        "uci set network.vpn.proto='pppoe'",
        f"uci set network.vpn.ifname='{wan_iface}'",
        "uci set network.vpn.peerdns='1'",
        "uci set network.vpn.defaultroute='1'",
        "uci set network.vpn.ipv6='0'",
        "uci set network.vpn.disabled='0'",
        "uci commit network"
    ]
    
    if pppoe_login:
        general_cmds.append(f"uci set network.vpn.username='{pppoe_login}'")
    if pppoe_password:
        general_cmds.append(f"uci set network.vpn.password='{pppoe_password}'")

    for cmd in general_cmds:
        client.exec_command(cmd)

    disable_igmp(client, log)
    enable_auto_update(client, log)

    if enable_wan:
        firewall_cmds = [
            "uci set firewall.ssh=rule", "uci set firewall.ssh.name='Allow-SSH-WAN'",
            "uci set firewall.ssh.src='wan'", "uci set firewall.ssh.dest_port='22'",
            "uci set firewall.ssh.proto='tcp'", "uci set firewall.ssh.target='ACCEPT'",
            "uci set firewall.ssh.enabled='1'",
            "uci set firewall.http=rule", "uci set firewall.http.name='Allow-HTTP-WAN'",
            "uci set firewall.http.src='wan'", "uci set firewall.http.dest_port='80'",
            "uci set firewall.http.proto='tcp'", "uci set firewall.http.target='ACCEPT'",
            "uci set firewall.http.enabled='1'",
            "uci set firewall.https=rule", "uci set firewall.https.name='Allow-HTTPS-WAN'",
            "uci set firewall.https.src='wan'", "uci set firewall.https.dest_port='443'",
            "uci set firewall.https.proto='tcp'", "uci set firewall.https.target='ACCEPT'",
            "uci set firewall.https.enabled='1'",
            "uci commit firewall"
        ]
        for cmd in firewall_cmds:
            client.exec_command(cmd)

    if wifi_ssid or wifi_password:
        log(f"Настройка Wi-Fi...")
        if "AX-10" in router_model.upper():
            stdin, stdout, stderr = client.exec_command("ls /etc/wireless/")
            wireless_dirs = stdout.read().decode()
            if "mt7915" in wireless_dirs:
                wifi_file_2g = "/etc/wireless/mt7915/mt7915.dbdc.b0.dat"
                wifi_file_5g = "/etc/wireless/mt7915/mt7915.dbdc.b1.dat"

        ssid_2g = escape_sed(wifi_ssid) if wifi_ssid else ""
        ssid_5g = escape_sed(f"{wifi_ssid}-5G") if wifi_ssid else ""
        passwd = escape_sed(wifi_password) if wifi_password else ""
        
        wifi_cmds = []
        if wifi_ssid:
            wifi_cmds.extend([
                f"sed -i 's|^SSID1=.*|SSID1={ssid_2g}|' {wifi_file_2g}",
                f"sed -i 's|^SSID1=.*|SSID1={ssid_5g}|' {wifi_file_5g}"
            ])
        if wifi_password:
            wifi_cmds.extend([
                f"sed -i 's|^WPAPSK1=.*|WPAPSK1={passwd}|' {wifi_file_2g}",
                f"sed -i 's|^WPAPSK1=.*|WPAPSK1={passwd}|' {wifi_file_5g}"
            ])
        for cmd in wifi_cmds:
            client.exec_command(cmd)

    log("Создание скрипта для будущих сбросов (uci-defaults)...")
    with tempfile.TemporaryDirectory() as tmpdir:
        script_path = os.path.join(tmpdir, "99-custom")
        with open(script_path, "w", newline="\n") as f:
            f.write("#!/bin/sh\n")
            f.write("sleep 10\n")
            
            f.write("uci set network.wan.proto='none'\n")
            f.write("uci set network.vpn.proto='pppoe'\n")
            f.write(f"uci set network.vpn.ifname='{wan_iface}'\n")
            f.write("uci set network.vpn.disabled='0'\n")
            
            if pppoe_login:
                f.write(f"uci set network.vpn.username='{pppoe_login}'\n")
            if pppoe_password:
                f.write(f"uci set network.vpn.password='{pppoe_password}'\n")
                
            f.write("uci commit network\n")
            
            f.write("uci set igmpproxy.@igmpproxy[0].enable='0'\n")
            f.write("uci set igmpproxy.@igmpproxy[0].respawn='0'\n")
            f.write("uci commit igmpproxy\n")
            f.write("/etc/init.d/igmpproxy disable\n")
            f.write("rm -f /etc/rc.d/*igmpproxy*\n")
            
            f.write("uci set autoupdate.main.enable='1'\n")
            f.write("uci commit autoupdate\n")
            f.write("/etc/init.d/autoupdate enable\n")
            
            if wifi_ssid:
                f.write(f"sed -i 's|^SSID1=.*|SSID1={ssid_2g}|' {wifi_file_2g}\n")
                f.write(f"sed -i 's|^SSID1=.*|SSID1={ssid_5g}|' {wifi_file_5g}\n")
            if wifi_password:
                f.write(f"sed -i 's|^WPAPSK1=.*|WPAPSK1={passwd}|' {wifi_file_2g}\n")
                f.write(f"sed -i 's|^WPAPSK1=.*|WPAPSK1={passwd}|' {wifi_file_5g}\n")
            
            f.write("reload_config\n")
            f.write("sleep 3\n")
            f.write("ubus call network.interface.vpn up\n")
            f.write("sleep 1\n")
            f.write("ifup vpn\n")
            f.write("exit 0\n")
        
        try:
            with scp.SCPClient(client.get_transport()) as scp_client:
                scp_client.put(script_path, "/tmp/99-custom")
        except Exception as e:
            log(f"  [ОШИБКА] Не удалось загрузить файл: {e}")
            raise
    
    client.exec_command("mkdir -p /etc/uci-defaults")
    client.exec_command("mv /tmp/99-custom /etc/uci-defaults/99-custom")
    client.exec_command("chmod +x /etc/uci-defaults/99-custom")

    if reboot:
        log("Перезагрузка роутера для применения настроек...")
        try:
            client.exec_command("reboot")
        except Exception:
            pass
        time.sleep(5)

def set_admin_password(client, new_password, log=print):
    log("Смена пароля администратора...")
    cmd = "passwd Admin"
    stdin, stdout, stderr = client.exec_command(cmd)
    stdin.write(f"{new_password}\n")
    stdin.write(f"{new_password}\n")
    stdin.flush()
    if stdout.channel.recv_exit_status() == 0:
        log("  Пароль администратора успешно изменён.")
    else:
        error_msg = stderr.read().decode().strip()
        log(f"  [ОШИБКА] Не удалось сменить пароль: {error_msg}")
        raise RuntimeError(f"passwd failed: {error_msg}")