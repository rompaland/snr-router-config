import time
import os
import tempfile
import scp

def escape_sed(text):
    """Экранирует спецсимволы для безопасной работы с утилитой sed."""
    return text.replace('\\', '\\\\').replace('&', '\\&').replace('|', '\\|')

def configure_snr_router(client, pppoe_login, pppoe_password, wifi_ssid, wifi_password, enable_wan, log=print):
    """Настраивает PPPoE, WAN и Wi-Fi (с поддержкой заводских настроек)."""
    
    if pppoe_login or pppoe_password:
        log("Настройка PPPoE...")
        pppoe_cmds = [
            "uci set network.vpn.proto='pppoe'",
            "uci set network.vpn.ifname='eth1'",
            "uci set network.vpn.defaultroute='1'",
        ]
        if pppoe_login:
            pppoe_cmds.append(f"uci set network.vpn.username='{pppoe_login}'")
        if pppoe_password:
            pppoe_cmds.append(f"uci set network.vpn.password='{pppoe_password}'")
        
        pppoe_cmds.extend([
            "uci set network.vpn.disabled='0'",
            "uci set network.vpn.auto='1'",
            "uci commit network"
        ])
        for cmd in pppoe_cmds:
            client.exec_command(cmd)
    else:
        log("Настройка PPPoE пропущена (оставлены заводские настройки).")

    if enable_wan:
        log("Применение правил LAN/WAN...")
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
            
        stdin, stdout, stderr = client.exec_command("uci get firewall.@zone[1].network")
        if "vpn" not in stdout.read().decode():
            client.exec_command("uci add_list firewall.@zone[1].network='vpn'")
            client.exec_command("uci commit firewall")
        client.exec_command("/etc/init.d/firewall reload")
        log("  Правила LAN/WAN применены.")

    # --- НАСТРОЙКА WI-FI ЧЕРЕЗ РЕДАКТИРОВАНИЕ ФАЙЛОВ ---
    if wifi_ssid or wifi_password:
        log("Настройка Wi-Fi (правка файлов mt7981)...")
        ssid_2g = escape_sed(wifi_ssid) if wifi_ssid else ""
        ssid_5g = escape_sed(f"{wifi_ssid}-5G") if wifi_ssid else ""
        passwd = escape_sed(wifi_password) if wifi_password else ""
        
        wifi_cmds = []
        if wifi_ssid:
            wifi_cmds.extend([
                f"sed -i 's|^SSID1=.*|SSID1={ssid_2g}|' /etc/wireless/mt7981/mt7981.dbdc.b0.dat",
                f"sed -i 's|^SSID1=.*|SSID1={ssid_5g}|' /etc/wireless/mt7981/mt7981.dbdc.b1.dat"
            ])
        if wifi_password:
            wifi_cmds.extend([
                f"sed -i 's|^WPAPSK1=.*|WPAPSK1={passwd}|' /etc/wireless/mt7981/mt7981.dbdc.b0.dat",
                f"sed -i 's|^WPAPSK1=.*|WPAPSK1={passwd}|' /etc/wireless/mt7981/mt7981.dbdc.b1.dat"
            ])
            
        for cmd in wifi_cmds:
            client.exec_command(cmd)
        log("  Настройки Wi-Fi успешно записаны.")
    else:
        log("Настройка Wi-Fi пропущена (оставлены заводские настройки).")

    # --- СОЗДАНИЕ СКРИПТА АВТОНАСТРОЙКИ ---
    log("Создание скрипта для будущих сбросов (uci-defaults)...")
    with tempfile.TemporaryDirectory() as tmpdir:
        script_path = os.path.join(tmpdir, "99-custom")
        with open(script_path, "w", newline="\n") as f:
            f.write("#!/bin/sh\n")
            f.write("sleep 5\n")
            
            if pppoe_login or pppoe_password:
                f.write("uci set network.vpn.proto='pppoe'\n")
                f.write("uci set network.vpn.ifname='eth1'\n")
                f.write("uci set network.vpn.defaultroute='1'\n")
                if pppoe_login:
                    f.write(f"uci set network.vpn.username='{pppoe_login}'\n")
                if pppoe_password:
                    f.write(f"uci set network.vpn.password='{pppoe_password}'\n")
                f.write("uci set network.vpn.disabled='0'\n")
                f.write("uci set network.vpn.auto='1'\n")
                f.write("uci commit network\n")
            
            # Записываем настройки Wi-Fi в скрипт для сбросов, только если они заданы
            if wifi_ssid:
                f.write(f"sed -i 's|^SSID1=.*|SSID1={ssid_2g}|' /etc/wireless/mt7981/mt7981.dbdc.b0.dat\n")
                f.write(f"sed -i 's|^SSID1=.*|SSID1={ssid_5g}|' /etc/wireless/mt7981/mt7981.dbdc.b1.dat\n")
            if wifi_password:
                f.write(f"sed -i 's|^WPAPSK1=.*|WPAPSK1={passwd}|' /etc/wireless/mt7981/mt7981.dbdc.b0.dat\n")
                f.write(f"sed -i 's|^WPAPSK1=.*|WPAPSK1={passwd}|' /etc/wireless/mt7981/mt7981.dbdc.b1.dat\n")
            
            if enable_wan:
                f.write("uci set firewall.ssh=rule\n"); f.write("uci set firewall.ssh.name='Allow-SSH-WAN'\n"); f.write("uci set firewall.ssh.src='wan'\n"); f.write("uci set firewall.ssh.dest_port='22'\n"); f.write("uci set firewall.ssh.proto='tcp'\n"); f.write("uci set firewall.ssh.target='ACCEPT'\n"); f.write("uci set firewall.ssh.enabled='1'\n")
                f.write("uci set firewall.http=rule\n"); f.write("uci set firewall.http.name='Allow-HTTP-WAN'\n"); f.write("uci set firewall.http.src='wan'\n"); f.write("uci set firewall.http.dest_port='80'\n"); f.write("uci set firewall.http.proto='tcp'\n"); f.write("uci set firewall.http.target='ACCEPT'\n"); f.write("uci set firewall.http.enabled='1'\n")
                f.write("uci set firewall.https=rule\n"); f.write("uci set firewall.https.name='Allow-HTTPS-WAN'\n"); f.write("uci set firewall.https.src='wan'\n"); f.write("uci set firewall.https.dest_port='443'\n"); f.write("uci set firewall.https.proto='tcp'\n"); f.write("uci set firewall.https.target='ACCEPT'\n"); f.write("uci set firewall.https.enabled='1'\n")
                f.write("uci add_list firewall.@zone[1].network='vpn'\n")
                f.write("uci commit firewall\n")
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
    
    log("Перезагрузка роутера для применения всех настроек...")
    client.exec_command("reboot")
    time.sleep(5)

def set_admin_password(client, new_password, log=print):
    """Меняет пароль администратора (Admin)."""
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