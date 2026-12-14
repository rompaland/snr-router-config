import customtkinter as ctk
from tkinter import messagebox
import threading
import queue
import datetime
import paramiko
import time
import os
import docx
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
import drivers.snr as snr
import warnings
from cryptography.utils import CryptographyDeprecationWarning

warnings.filterwarnings("ignore", category=CryptographyDeprecationWarning)

paramiko.Transport._preferred_keys = (
    'ssh-rsa', 'rsa-sha2-512', 'rsa-sha2-256', 'ssh-ed25519', 'ecdsa-sha2-nistp256'
)
paramiko.Transport._preferred_pubkeys = (
    'ssh-rsa', 'rsa-sha2-512', 'rsa-sha2-256', 'ssh-ed25519', 'ecdsa-sha2-nistp256'
)

ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")

class RouterApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Настройка роутеров SNR")
        self.geometry("520x880") 
        
        self.log_queue = queue.Queue()
        self.create_widgets()
        self.after(100, self.poll_log_queue)

    def create_widgets(self):
        main_frame = ctk.CTkFrame(self)
        main_frame.pack(fill="both", expand=True, padx=15, pady=15)
        main_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(main_frame, text="Модель роутера:").grid(row=0, column=0, sticky="w", pady=5)
        self.router_model = ctk.CTkComboBox(main_frame, values=["SNR-CPE-MD2", "SNR AX-2", "SNR AX-10", "SNR AC-12"])
        self.router_model.grid(row=0, column=1, sticky="ew", pady=5)

        ctk.CTkLabel(main_frame, text="IP роутера:").grid(row=1, column=0, sticky="w", pady=5)
        self.router_ip = ctk.CTkEntry(main_frame); self.router_ip.insert(0, "192.168.1.1"); self.router_ip.grid(row=1, column=1, sticky="ew", pady=5)

        ctk.CTkLabel(main_frame, text="Логин SSH:").grid(row=2, column=0, sticky="w", pady=5)
        self.ssh_login = ctk.CTkEntry(main_frame); self.ssh_login.insert(0, "Admin"); self.ssh_login.grid(row=2, column=1, sticky="ew", pady=5)

        ctk.CTkLabel(main_frame, text="Пароль SSH:").grid(row=3, column=0, sticky="w", pady=5)
        self.ssh_pass = ctk.CTkEntry(main_frame, show="*"); self.ssh_pass.insert(0, "Admin"); self.ssh_pass.grid(row=3, column=1, sticky="ew", pady=5)

        ctk.CTkLabel(main_frame, text="PPPoE логин:").grid(row=4, column=0, sticky="w", pady=5)
        self.pppoe_login = ctk.CTkEntry(main_frame, placeholder_text="Оставьте пустым, чтобы не менять")
        self.pppoe_login.grid(row=4, column=1, sticky="ew", pady=5)

        ctk.CTkLabel(main_frame, text="PPPoE пароль:").grid(row=5, column=0, sticky="w", pady=5)
        self.pppoe_pass = ctk.CTkEntry(main_frame, show="*", placeholder_text="Оставьте пустым, чтобы не менять")
        self.pppoe_pass.grid(row=5, column=1, sticky="ew", pady=5)

        ctk.CTkLabel(main_frame, text="Wi-Fi SSID:").grid(row=6, column=0, sticky="w", pady=5)
        self.wifi_ssid = ctk.CTkEntry(main_frame, placeholder_text="Оставьте пустым, чтобы не менять")
        self.wifi_ssid.grid(row=6, column=1, sticky="ew", pady=5)

        ctk.CTkLabel(main_frame, text="Wi-Fi пароль:").grid(row=7, column=0, sticky="w", pady=5)
        self.wifi_pass = ctk.CTkEntry(main_frame, show="*", placeholder_text="Оставьте пустым, чтобы не менять")
        self.wifi_pass.grid(row=7, column=1, sticky="ew", pady=5)

        ctk.CTkLabel(main_frame, text="Новый пароль админа:").grid(row=8, column=0, sticky="w", pady=5)
        self.new_admin_pass = ctk.CTkEntry(main_frame, show="*", placeholder_text="Оставьте пустым, чтобы не менять")
        self.new_admin_pass.grid(row=8, column=1, sticky="ew", pady=5)

        ctk.CTkLabel(main_frame, text="Примечание:").grid(row=9, column=0, sticky="w", pady=5)
        self.note_entry = ctk.CTkEntry(main_frame, placeholder_text="Необязательно")
        self.note_entry.grid(row=9, column=1, sticky="ew", pady=5)

        self.show_pass_var = ctk.BooleanVar(value=False)
        self.show_pass_cb = ctk.CTkCheckBox(
            main_frame, text="Показать пароли", variable=self.show_pass_var, command=self.toggle_passwords
        )
        self.show_pass_cb.grid(row=10, column=1, sticky="w", pady=5)

        self.update_fw_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(main_frame, text="Обновить прошивку до последней (через SSH)", variable=self.update_fw_var).grid(row=11, column=1, sticky="w", pady=5)

        self.enable_wan_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(main_frame, text="Открыть доступ по WAN (SSH, HTTP, HTTPS)", variable=self.enable_wan_var).grid(row=12, column=1, sticky="w", pady=5)

        self.action_button = ctk.CTkButton(main_frame, text="Настроить", command=self.on_click, height=40, font=("", 14, "bold"))
        self.action_button.grid(row=13, column=0, sticky="ew", padx=(0, 5), pady=15)

        self.print_button = ctk.CTkButton(main_frame, text="Сформировать карточку", command=self.generate_card, height=40, fg_color="gray", hover_color="darkgray")
        self.print_button.grid(row=13, column=1, sticky="ew", padx=(5, 0), pady=15)

        ctk.CTkLabel(main_frame, text="Лог:").grid(row=14, column=0, columnspan=2, sticky="w")
        self.log_box = ctk.CTkTextbox(main_frame, height=150, font=("Consolas", 12))
        self.log_box.grid(row=15, column=0, columnspan=2, sticky="nsew", pady=5)
        self.log_box.configure(state="disabled")
        main_frame.grid_rowconfigure(15, weight=1)

    def toggle_passwords(self):
        show_char = "" if self.show_pass_var.get() else "*"
        self.ssh_pass.configure(show=show_char)
        self.pppoe_pass.configure(show=show_char)
        self.wifi_pass.configure(show=show_char)
        self.new_admin_pass.configure(show=show_char)

    def log(self, msg: str):
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.log_queue.put(f"[{timestamp}] {msg}")

    def poll_log_queue(self):
        try:
            while True:
                msg = self.log_queue.get_nowait()
                self.log_box.configure(state="normal")
                self.log_box.insert("end", msg + "\n")
                self.log_box.see("end")
                self.log_box.configure(state="disabled")
        except queue.Empty:
            pass
        finally:
            self.after(100, self.poll_log_queue)

    def generate_card(self):
        try:
            model = self.router_model.get()
            ip = self.router_ip.get()
            admin_login = self.ssh_login.get()
            admin_pass = self.new_admin_pass.get() or self.ssh_pass.get()
            ssid_2g = self.wifi_ssid.get()
            ssid_5g = f"{ssid_2g}-5GHZ" if ssid_2g else ""
            wifi_pass = self.wifi_pass.get()
            note = self.note_entry.get()

            doc = docx.Document()
            title = doc.add_heading('Настройки роутера', 0)
            title.alignment = WD_ALIGN_PARAGRAPH.CENTER
            
            table = doc.add_table(rows=8, cols=3)
            table.style = 'Table Grid'

            table.cell(0, 0).text = "Модель роутера"
            table.cell(0, 1).merge(table.cell(0, 2)).text = model

            table.cell(1, 0).text = "IP адрес роутера"
            table.cell(1, 1).merge(table.cell(1, 2)).text = ip

            table.cell(2, 0).merge(table.cell(3, 0)).text = "Данные для входа в настройки роутера"
            table.cell(2, 1).text = "Логин"
            table.cell(2, 2).text = "Пароль"
            table.cell(3, 1).text = admin_login
            table.cell(3, 2).text = admin_pass

            table.cell(4, 0).merge(table.cell(5, 0)).text = "Имя Wi-Fi сети"
            table.cell(4, 1).text = "2.4 GHz"
            table.cell(4, 2).text = "5 GHz"
            table.cell(5, 1).text = ssid_2g
            table.cell(5, 2).text = ssid_5g

            table.cell(6, 0).text = "Пароль Wi-Fi сети"
            table.cell(6, 1).merge(table.cell(6, 2)).text = wifi_pass

            table.cell(7, 0).text = "Примечание"
            table.cell(7, 1).merge(table.cell(7, 2)).text = note

            filename = f"Карточка_{ip}.docx"
            doc.save(filename)
            
            if os.name == 'nt':
                os.startfile(filename)
                
            messagebox.showinfo("Успех", f"Карточка сохранена как {filename}")
            
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось создать карточку:\n{e}")

    def on_click(self):
        fields = [
            self.pppoe_login.get().strip(), self.pppoe_pass.get().strip(),
            self.wifi_ssid.get().strip(), self.wifi_pass.get().strip(),
            self.new_admin_pass.get().strip()
        ]
        if not any(fields) and not self.enable_wan_var.get() and not self.update_fw_var.get():
            messagebox.showwarning("Проверка", "Заполните хотя бы одно поле для настройки")
            return
            
        self.action_button.configure(state="disabled", text="Настраиваю...")
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")
        threading.Thread(target=self.run_config, daemon=True).start()

    def run_config(self):
        client = None
        ip = self.router_ip.get().strip()
        login = self.ssh_login.get().strip()
        password = self.ssh_pass.get() 
        new_password = self.new_admin_pass.get()
        model = self.router_model.get()
        pppoe_user = self.pppoe_login.get().strip()
        pppoe_pass = self.pppoe_pass.get()
        update_fw = self.update_fw_var.get()
        
        pppoe_configured = bool(pppoe_user or pppoe_pass)
        
        try:
            self.log(f"Подключение к {ip} (пользователь: {login})...")
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            
            client.connect(hostname=ip, username=login, password=password, timeout=10)
            self.log("Подключение установлено.")

            # --- ЭТАП 1: ОБНОВЛЕНИЕ ПРОШИВКИ ЧЕРЕЗ UBUS ---
            if update_fw:
                self.log("Запуск обновления прошивки (команда ubus fwupdate)...")
                update_success = snr.trigger_ubus_update(client, log=self.log)
                
                if update_success:
                    self.log("Ожидание проверки и установки обновления (5 минут)...")
                    try: client.close()
                    except: pass
                    
                    time.sleep(300) # Ждем 5 минут
                    
                    self.log("Попытка подключения после возможного обновления...")
                    connected = False
                    for attempt in range(15):
                        try:
                            client = paramiko.SSHClient()
                            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                            # Если обновление прошло, пароль сбросится на Admin
                            client.connect(hostname=ip, username="Admin", password="Admin", timeout=10)
                            connected = True
                            self.log("Роутер доступен.")
                            break
                        except Exception:
                            # Если старый пароль все еще работает, значит обновления не было
                            try:
                                client.connect(hostname=ip, username="Admin", password=password, timeout=5)
                                connected = True
                                self.log("Роутер доступен (обновление не потребовалось).")
                                break
                            except:
                                time.sleep(30)
                    
                    if not connected:
                        raise RuntimeError("Не удалось подключиться к роутеру после обновления.")
            
            # --- ЭТАП 2: НАСТРОЙКА ---
            self.log("Применение настроек PPPoE и Wi-Fi...")
            try:
                snr.configure_snr_router(
                    client, model, pppoe_user, pppoe_pass,
                    self.wifi_ssid.get().strip(), self.wifi_pass.get(), self.enable_wan_var.get(), reboot=True, log=self.log
                )
            except Exception as e:
                err_str = str(e)
                if "10054" in err_str or "Socket" in err_str or "Connection" in err_str or "EOF" in err_str:
                    self.log("⚠️ Соединение прервано. Ожидаем...")
                else:
                    raise

            try: client.close()
            except: pass
            client = None
            
            self.log("Ожидание перезагрузки роутера (до 3 минут)...")
            time.sleep(45) 
            
            # --- ЭТАП 3: ПОСТ-НАСТРОЙКА ---
            connected = False
            for attempt in range(10):
                self.log(f"Попытка SSH-подключения ({attempt+1}/10)...")
                passwords_to_try = []
                if new_password: passwords_to_try.append(new_password)
                if password: passwords_to_try.append(password)
                passwords_to_try.append("Admin")
                passwords_to_try = list(dict.fromkeys(passwords_to_try))

                for pwd in passwords_to_try:
                    try:
                        client = paramiko.SSHClient()
                        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                        client.connect(hostname=ip, username="Admin", password=pwd, timeout=5)
                        connected = True
                        current_password = pwd 
                        self.log(f"Роутер загрузился, SSH восстановлен.")
                        break 
                    except paramiko.AuthenticationException:
                        client = None
                    except Exception:
                        client = None
                if connected: break 
                time.sleep(15)

            if not connected:
                raise RuntimeError("Не удалось подключиться к роутеру после перезагрузки.")

            self.log("Ожидание инициализации служб (10 сек)...")
            time.sleep(10)

            if new_password and current_password != new_password:
                snr.set_admin_password(client, new_password, log=self.log)
                current_password = new_password 

            # --- ПРОВЕРКА СТАТУСА VPN ---
            if pppoe_configured:
                self.log("Проверка статуса PPPoE (интерфейс vpn)...")
                stdin, stdout, stderr = client.exec_command("ifstatus vpn")
                status = stdout.read().decode()
                
                if '"up": true' in status:
                    self.log("  ✅ PPPoE-соединение успешно поднято!")
                else:
                    self.log("  ⚠️ PPPoE не поднялось (возможно, нет линка от провайдера).")

            self.log("✅ Все операции успешно завершены. Роутер готов к выдаче.")
            
        except Exception as e:
            self.log(f"❌ Ошибка: {e}")
            self.after(0, lambda: messagebox.showerror("Ошибка", str(e)))
        finally:
            if client:
                try: client.close()
                except: pass
            self.after(0, lambda: self.action_button.configure(state="normal", text="Настроить"))

if __name__ == "__main__":
    app = RouterApp()
    app.mainloop()