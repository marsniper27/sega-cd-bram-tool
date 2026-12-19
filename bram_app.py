"""Desktop app for dumping and restoring Sega CD internal backup RAM."""
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from bram_link import CMD_PING, dump_bram, list_serial_ports, open_bridge, restore_bram, send_command

NAVY = "#10243a"
PANEL = "#17324d"
CREAM = "#f4efe4"
AMBER = "#e0a23a"
WHITE = "#f7f3ea"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Sega CD BRAM Tool")
        self.geometry("780x540")
        self.minsize(740, 500)
        self.configure(bg=NAVY)

        self.port = tk.StringVar()
        self.status = tk.StringVar(value="Boot the BRAM tool disc and wait for its menu.")

        header = tk.Frame(self, bg=NAVY)
        header.pack(fill="x", padx=18, pady=(16, 8))
        tk.Label(header, text="SEGA CD BRAM TOOL", fg=AMBER, bg=NAVY, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        tk.Label(header, text="Back up or restore internal save RAM", fg=WHITE, bg=NAVY, font=("Segoe UI", 18, "bold")).pack(anchor="w")
        tk.Label(
            header,
            text="Leave the disc menu on screen. The PC can start the transfer, and START or C still work.",
            fg=CREAM,
            bg=NAVY,
            wraplength=720,
            justify="left",
        ).pack(anchor="w", pady=(4, 0))

        body = tk.Frame(self, bg=PANEL)
        body.pack(fill="both", expand=True, padx=18, pady=(0, 18))

        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", padx=14, pady=14)
        tk.Label(row, text="Nano port", fg=WHITE, bg=PANEL, font=("Segoe UI", 10, "bold")).pack(side="left")
        self.port_box = ttk.Combobox(row, textvariable=self.port, width=16, state="readonly")
        self.port_box.pack(side="left", padx=8)
        ttk.Button(row, text="Refresh", command=self.refresh_ports).pack(side="left")
        ttk.Button(row, text="1  Check Nano", command=self.check_nano).pack(side="left", padx=8)

        buttons = tk.Frame(body, bg=PANEL)
        buttons.pack(fill="x", padx=14)
        ttk.Button(buttons, text="2  Back up console", command=self.backup).pack(side="left")
        ttk.Button(buttons, text="3  Write file to console", command=self.restore).pack(side="left", padx=8)

        tk.Label(body, textvariable=self.status, fg=AMBER, bg=PANEL, wraplength=720, justify="left").pack(anchor="w", padx=14, pady=10)
        self.log = tk.Text(body, height=12, wrap="word", bg="#0c1b2c", fg=CREAM, insertbackground=CREAM, relief="flat")
        self.log.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.refresh_ports()

    def refresh_ports(self):
        ports = list_serial_ports()
        self.port_box["values"] = ports
        if ports and self.port.get() not in ports:
            self.port.set(ports[0])
        self.write_log("Ports: " + (", ".join(ports) if ports else "none found"))

    def write_log(self, text):
        self.log.insert("end", text + "\n")
        self.log.see("end")

    def set_status(self, text):
        self.status.set(text)
        self.write_log(text)

    def run_job(self, work):
        port = self.port.get()
        if not port:
            messagebox.showerror("Sega CD BRAM Tool", "Select the Nano COM port.")
            return

        def worker():
            try:
                work(port)
            except Exception as exc:
                self.after(0, lambda: self.fail(str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def fail(self, text):
        self.set_status(text)
        messagebox.showerror("Sega CD BRAM Tool", text)

    def check_nano(self):
        def work(port):
            with open_bridge(port) as ser:
                send_command(ser, CMD_PING)
            self.after(0, lambda: self.set_status("Nano answered. Boot the BRAM tool disc, then back up or write."))

        self.run_job(work)

    def backup(self):
        path = filedialog.asksaveasfilename(
            title="Save backup",
            defaultextension=".brm",
            filetypes=[("Sega CD backup RAM", "*.brm"), ("All files", "*.*")],
        )
        if not path:
            return

        def work(port):
            self.after(0, lambda: self.set_status("Dumping. Leave the BRAM tool menu on screen."))
            crc = dump_bram(port, path, remote=True, progress=lambda text: self.after(0, lambda: self.set_status(text)))
            self.after(0, lambda: self.set_status(f"Saved {path} (CRC {crc:04X})."))

        self.run_job(work)

    def restore(self):
        path = filedialog.askopenfilename(
            title="Choose a backup to write",
            filetypes=[("Sega CD backup RAM", "*.brm"), ("All files", "*.*")],
        )
        if not path:
            return
        if not messagebox.askyesno(
            "Write backup RAM",
            "This replaces the console's internal backup RAM with the selected file.\n\nContinue?",
        ):
            return

        def work(port):
            self.after(0, lambda: self.set_status("Writing. Leave the BRAM tool menu on screen."))
            crc = restore_bram(
                port,
                path,
                remote=True,
                progress=lambda text: self.after(0, lambda: self.set_status(text)),
            )
            self.after(
                0,
                lambda: self.set_status(
                    f"Sent {path} (CRC {crc:04X}). Green DONE on the console means the write passed."
                ),
            )

        self.run_job(work)


if __name__ == "__main__":
    App().mainloop()
