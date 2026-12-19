"""Desktop app for dumping and restoring Sega CD internal backup RAM."""
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from bram_link import CMD_PING, dump_bram, list_serial_ports, open_bridge, restore_bram, send_command


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Sega CD BRAM Tool")
        self.geometry("640x420")
        self.minsize(560, 380)

        self.port = tk.StringVar()
        self.status = tk.StringVar(value="Boot the BRAM tool disc and wait for its menu.")

        pad = {"padx": 12, "pady": 6}
        ttk.Label(self, text="Sega CD backup RAM", font=("Segoe UI", 16, "bold")).pack(anchor="w", **pad)
        ttk.Label(
            self,
            text="The PC asks the console to dump or restore. START and C still work as a fallback.",
            wraplength=600,
        ).pack(anchor="w", padx=12)

        row = ttk.Frame(self)
        row.pack(fill="x", **pad)
        ttk.Label(row, text="Nano port").pack(side="left")
        self.port_box = ttk.Combobox(row, textvariable=self.port, width=16, state="readonly")
        self.port_box.pack(side="left", padx=8)
        ttk.Button(row, text="Refresh", command=self.refresh_ports).pack(side="left")
        ttk.Button(row, text="Check Nano", command=self.check_nano).pack(side="left", padx=8)

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", **pad)
        ttk.Button(buttons, text="Back up console", command=self.backup).pack(side="left")
        ttk.Button(buttons, text="Write file to console", command=self.restore).pack(side="left", padx=8)

        ttk.Label(self, textvariable=self.status, wraplength=600).pack(anchor="w", **pad)
        self.log = tk.Text(self, height=12, wrap="word")
        self.log.pack(fill="both", expand=True, padx=12, pady=(0, 12))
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
