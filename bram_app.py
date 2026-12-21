"""Desktop app for dumping, restoring, and arranging Sega CD internal backup RAM."""
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from bram_files import (
    SAVE_EXT,
    build_image,
    extract_to_library,
    free_blocks_for,
    list_saves,
    load_library,
    safe_name,
)
from build_iso import REGIONS, BuildError, detect_region, read_sector0, resolve_donor
from build_iso import build_image as build_disc_image
from bram_link import (
    CMD_PING,
    dump_bram,
    list_serial_ports,
    load_memory_size,
    open_bridge,
    restore_bram,
    save_memory_size,
    send_command,
)

SIZE_LABELS = {
    8192: "8 KB, standard internal backup RAM",
    32768: "32 KB, FM18W08 FRAM with 32 KB BIOS",
}
LABEL_SIZES = {label: size for size, label in SIZE_LABELS.items()}

NAVY = "#10243a"
PANEL = "#17324d"
CREAM = "#f4efe4"
AMBER = "#e0a23a"
WHITE = "#f7f3ea"
LIBRARY = Path(__file__).resolve().parent / "save_library"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Sega CD BRAM Tool")
        self.geometry("860x760")
        self.minsize(780, 600)
        self.configure(bg=NAVY)

        self.port = tk.StringVar()
        self.memory_size = load_memory_size()
        self.size_choice = tk.StringVar(value=SIZE_LABELS[self.memory_size])
        self.status = tk.StringVar(value="Boot the BRAM tool disc and wait for its menu.")
        self.library_status = tk.StringVar(value="Import a backup to separate its game saves.")
        self.checked = set()
        self.library_items = {}

        header = tk.Frame(self, bg=NAVY)
        header.pack(fill="x", padx=18, pady=(16, 8))
        tk.Label(header, text="SEGA CD BRAM TOOL", fg=AMBER, bg=NAVY, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        tk.Label(header, text="Back up, restore, and swap internal saves", fg=WHITE, bg=NAVY, font=("Segoe UI", 18, "bold")).pack(anchor="w")

        style = ttk.Style(self)
        style.configure("TNotebook", background=NAVY, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(14, 6))

        tabs = ttk.Notebook(self)
        tabs.pack(fill="both", expand=True, padx=18, pady=(0, 18))
        transfer = tk.Frame(tabs, bg=PANEL)
        library = tk.Frame(tabs, bg=PANEL)
        disc = tk.Frame(tabs, bg=PANEL)
        tabs.add(transfer, text="Transfer")
        tabs.add(library, text="Save library")
        tabs.add(disc, text="Build disc")
        self.build_transfer(transfer)
        self.build_library(library)
        self.build_disc(disc)
        self.refresh_ports()
        self.refresh_library()

    def build_transfer(self, body):
        tk.Label(
            body,
            text="Leave the disc menu on screen. The PC can start the transfer, and START or C still work.",
            fg=CREAM,
            bg=PANEL,
            wraplength=760,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(14, 4))

        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", padx=14, pady=10)
        tk.Label(row, text="Nano port", fg=WHITE, bg=PANEL, font=("Segoe UI", 10, "bold")).pack(side="left")
        self.port_box = ttk.Combobox(row, textvariable=self.port, width=16, state="readonly")
        self.port_box.pack(side="left", padx=8)
        ttk.Button(row, text="Refresh", command=self.refresh_ports).pack(side="left")
        ttk.Button(row, text="1  Check Nano", command=self.check_nano).pack(side="left", padx=8)

        size_row = tk.Frame(body, bg=PANEL)
        size_row.pack(fill="x", padx=14, pady=(0, 8))
        tk.Label(size_row, text="Backup RAM size", fg=WHITE, bg=PANEL, font=("Segoe UI", 10, "bold")).pack(side="left")
        size_box = ttk.Combobox(
            size_row,
            textvariable=self.size_choice,
            values=list(SIZE_LABELS.values()),
            width=36,
            state="readonly",
        )
        size_box.pack(side="left", padx=8)
        size_box.bind("<<ComboboxSelected>>", self.change_size)
        tk.Label(
            body,
            text="Choose 32 KB only for an FM18W08 mod whose BIOS and address wiring expose the full 32 KB. "
            "A 32 KB write on memory that still mirrors the first 8 KB can overwrite the original saves. "
            "With a 32 KB FRAM that uses physical bank switches, use the 8 KB setting and set the switches to the bank you want to back up or write. "
            "This choice is remembered the next time the app opens.",
            fg=CREAM,
            bg=PANEL,
            wraplength=760,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(0, 6))

        buttons = tk.Frame(body, bg=PANEL)
        buttons.pack(fill="x", padx=14)
        ttk.Button(buttons, text="2  Back up console", command=self.backup).pack(side="left")
        ttk.Button(buttons, text="3  Write file to console", command=self.restore).pack(side="left", padx=8)

        tk.Label(body, textvariable=self.status, fg=AMBER, bg=PANEL, wraplength=760, justify="left").pack(anchor="w", padx=14, pady=10)
        self.log = tk.Text(body, height=14, wrap="word", bg="#0c1b2c", fg=CREAM, insertbackground=CREAM, relief="flat")
        self.log.pack(fill="both", expand=True, padx=14, pady=(0, 14))

    def build_library(self, body):
        tk.Label(
            body,
            text="Separate the saves in a backup, then check the saves to put into a new RAM set. The library can hold more saves than fit on the console at once.",
            fg=CREAM,
            bg=PANEL,
            wraplength=780,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(14, 8))

        buttons = tk.Frame(body, bg=PANEL)
        buttons.pack(fill="x", padx=14)
        ttk.Button(buttons, text="Import saves from backup", command=self.import_backup).pack(side="left")
        ttk.Button(buttons, text="Create RAM set", command=self.create_set).pack(side="left", padx=8)
        ttk.Button(buttons, text="Upload selected set to console", command=self.upload_set).pack(side="left")
        ttk.Button(buttons, text="Refresh", command=self.refresh_library).pack(side="left", padx=8)

        columns = ("use", "name", "blocks", "mode", "source")
        self.tree = ttk.Treeview(body, columns=columns, show="headings", selectmode="browse", height=14)
        headings = {
            "use": "Use",
            "name": "Save",
            "blocks": "Blocks",
            "mode": "Protection",
            "source": "From",
        }
        widths = {"use": 50, "name": 160, "blocks": 70, "mode": 110, "source": 340}
        for column in columns:
            self.tree.heading(column, text=headings[column])
            self.tree.column(column, width=widths[column], anchor="w")
        self.tree.pack(fill="both", expand=True, padx=14, pady=12)
        self.tree.bind("<Button-1>", self.toggle_row)
        self.tree.bind("<space>", self.toggle_selected)

        tk.Label(body, textvariable=self.library_status, fg=AMBER, bg=PANEL, wraplength=780, justify="left").pack(anchor="w", padx=14, pady=(0, 12))
        tk.Label(
            body,
            text=f"Library folder: {LIBRARY}",
            fg=CREAM,
            bg=PANEL,
            wraplength=780,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(0, 12))

    def change_size(self, _event=None):
        self.memory_size = LABEL_SIZES.get(self.size_choice.get(), 8192)
        try:
            save_memory_size(self.memory_size)
        except OSError as exc:
            messagebox.showerror("Backup RAM size", f"Could not save the memory size setting: {exc}")
            return
        self.set_status(f"Backup RAM size set to {self.memory_size // 1024} KB. This choice is saved for the next launch.")
        self.update_library_status()

    def build_disc(self, body):
        self.donor_path = tk.StringVar()
        self.region_choice = tk.StringVar(value="Automatic")
        self.disc_status = tk.StringVar(
            value="Choose a Sega CD game image or cue sheet from the same region as your console."
        )

        tk.Label(
            body,
            text="Build a bootable BRAM tool disc from a Sega CD game you own. The game supplies only the boot header and the regional security code. The tool programs are included with this app.",
            fg=CREAM,
            bg=PANEL,
            wraplength=780,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(14, 8))

        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", padx=14, pady=6)
        tk.Label(row, text="Game image", fg=WHITE, bg=PANEL, font=("Segoe UI", 10, "bold")).pack(side="left")
        ttk.Entry(row, textvariable=self.donor_path).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(row, text="Choose game...", command=self.choose_donor).pack(side="left")

        region_row = tk.Frame(body, bg=PANEL)
        region_row.pack(fill="x", padx=14, pady=6)
        tk.Label(region_row, text="Region", fg=WHITE, bg=PANEL, font=("Segoe UI", 10, "bold")).pack(side="left")
        self.region_labels = {"Automatic": "auto", "US": "us", "Europe / PAL": "europe", "Japan": "japan"}
        ttk.Combobox(
            region_row,
            textvariable=self.region_choice,
            values=list(self.region_labels),
            width=18,
            state="readonly",
        ).pack(side="left", padx=8)
        ttk.Button(region_row, text="Build disc image", command=self.create_disc).pack(side="left", padx=8)

        tk.Label(
            body,
            text="Automatic reads the security code and uses the matching region. The donor game must match the region of the console that will boot the disc. "
            "For a Europe / PAL or Japan security code, the builder fills the space after that shorter code with NOP instructions so the console continues into the tool.",
            fg=CREAM,
            bg=PANEL,
            wraplength=780,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(6, 8))

        tk.Label(body, textvariable=self.disc_status, fg=AMBER, bg=PANEL, wraplength=780, justify="left").pack(anchor="w", padx=14, pady=8)
        self.disc_log = tk.Text(body, height=12, wrap="word", bg="#0c1b2c", fg=CREAM, insertbackground=CREAM, relief="flat")
        self.disc_log.pack(fill="both", expand=True, padx=14, pady=(0, 14))

    def disc_log_line(self, text):
        self.disc_log.insert("end", text + "\n")
        self.disc_log.see("end")

    def choose_donor(self):
        path = filedialog.askopenfilename(
            title="Choose a Sega CD game image or cue sheet",
            filetypes=[
                ("Sega CD image or cue sheet", "*.cue *.iso *.bin"),
                ("Cue sheet", "*.cue"),
                ("Disc image", "*.iso *.bin"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        self.donor_path.set(path)
        try:
            image = resolve_donor(path)
            sector = read_sector0(image)
            if sector[:14] != b"SEGADISCSYSTEM":
                raise BuildError("This file is not a Sega CD Track 01 image.")
            detected, _size = detect_region(sector)
        except Exception as exc:
            self.disc_status.set(str(exc))
            return
        if detected:
            label = REGIONS[detected]["label"]
            self.disc_status.set(f"Detected {label} security code in {Path(image).name}.")
            self.disc_log_line(f"Selected {path}")
            self.disc_log_line(f"Track 01: {image}")
            self.disc_log_line(f"Detected region: {label}")
        else:
            self.disc_status.set("The security code in this file was not recognized as US, Europe / PAL, or Japan.")

    def create_disc(self):
        donor = self.donor_path.get().strip()
        if not donor:
            messagebox.showerror("Build disc", "Choose a Sega CD game image or cue sheet.")
            return
        output = filedialog.asksaveasfilename(
            title="Save the BRAM tool disc image",
            defaultextension=".iso",
            initialfile="scd_bram_tool.iso",
            initialdir=str(Path(__file__).resolve().parent),
            filetypes=[("Disc image", "*.iso"), ("All files", "*.*")],
        )
        if not output:
            return
        region = self.region_labels.get(self.region_choice.get(), "auto")
        try:
            result = build_disc_image(donor, output, region)
        except Exception as exc:
            self.disc_status.set(str(exc))
            messagebox.showerror("Build disc", str(exc))
            return
        message = (
            f"Built {result['output']} using the {result['region_label']} security code.\n"
            f"Cue sheet: {result['cue']}\n"
            "Burn the cue sheet with ImgBurn at 4x. Keep the ISO beside the cue sheet."
        )
        self.disc_status.set(message)
        self.disc_log_line(message)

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

        size = self.memory_size

        def work(port):
            self.after(0, lambda: self.set_status(f"Dumping {size // 1024} KB. Leave the BRAM tool menu on screen."))
            crc = dump_bram(
                port,
                path,
                remote=True,
                progress=lambda text: self.after(0, lambda: self.set_status(text)),
                size=size,
            )
            self.after(0, lambda: self.after_backup(path, crc))

        self.run_job(work)

    def after_backup(self, path, crc):
        self.set_status(f"Saved {path}, {Path(path).stat().st_size} bytes (CRC {crc:04X}).")
        try:
            names = [save.display_name for save in list_saves(Path(path).read_bytes())]
        except Exception as exc:
            self.write_log(f"Could not list saves: {exc}")
            return
        self.write_log("Saves in this backup: " + (", ".join(names) if names else "none"))
        if names and messagebox.askyesno("Save library", "Separate the individual saves from this backup into the save library?"):
            self.import_path(path)

    def restore(self):
        path = filedialog.askopenfilename(
            title="Choose a backup to write",
            filetypes=[("Sega CD backup RAM", "*.brm"), ("All files", "*.*")],
        )
        if not path:
            return
        size = self.memory_size
        try:
            file_size = Path(path).stat().st_size
        except OSError as exc:
            messagebox.showerror("Write backup RAM", str(exc))
            return
        if file_size != size:
            messagebox.showerror(
                "Write backup RAM",
                f"The selected file is {file_size} bytes, and the backup RAM size setting is {size} bytes.\n\n"
                "Choose a file that matches the setting, or change the setting to match the file and the console.",
            )
            return
        warning = "This replaces the console's internal backup RAM with the selected file."
        if size == 32768:
            warning += (
                "\n\nThe 32 KB setting is for an FM18W08 mod whose BIOS and address wiring expose the full 32 KB."
            )
        if not messagebox.askyesno(
            "Write backup RAM",
            warning + "\n\nContinue?",
        ):
            return
        self.write_image(path)

    def write_image(self, path):
        size = self.memory_size

        def work(port):
            self.after(0, lambda: self.set_status(f"Writing {size // 1024} KB. Leave the BRAM tool menu on screen."))
            crc = restore_bram(
                port,
                path,
                remote=True,
                progress=lambda text: self.after(0, lambda: self.set_status(text)),
                size=size,
            )
            self.after(
                0,
                lambda: self.set_status(
                    f"Sent {path} (CRC {crc:04X}). Green DONE on the console means the write passed."
                ),
            )

        self.run_job(work)

    def refresh_library(self):
        previous = set(self.checked)
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.library_items = {}
        try:
            entries = load_library(LIBRARY)
        except Exception as exc:
            self.library_status.set(f"Could not read the save library: {exc}")
            return
        self.checked = set()
        for path, save in entries:
            key = str(path)
            self.library_items[key] = save
            if key in previous:
                self.checked.add(key)
            self.tree.insert(
                "",
                "end",
                iid=key,
                values=(
                    "[x]" if key in self.checked else "[ ]",
                    save.name.decode("ascii", "replace").rstrip(),
                    save.blocks,
                    "Protected" if save.ecc else "Normal",
                    save.source,
                ),
            )
        self.update_library_status()

    def update_library_status(self):
        selected = [self.library_items[key] for key in self.checked if key in self.library_items]
        free = free_blocks_for(selected, self.memory_size)
        if free < 0:
            space = f"The selection is {-free} blocks over the internal backup RAM limit."
        else:
            space = f"{free} blocks would remain free."
        self.library_status.set(
            f"{len(self.library_items)} saves in the library. {len(selected)} selected for a {self.memory_size // 1024} KB RAM set. {space} Click a row to include or exclude it."
        )

    def toggle_row(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            self.toggle(row)

    def toggle_selected(self, _event):
        selection = self.tree.selection()
        if selection:
            self.toggle(selection[0])

    def toggle(self, key):
        if key in self.checked:
            self.checked.remove(key)
        else:
            self.checked.add(key)
        values = list(self.tree.item(key, "values"))
        values[0] = "[x]" if key in self.checked else "[ ]"
        self.tree.item(key, values=values)
        self.update_library_status()

    def import_backup(self):
        path = filedialog.askopenfilename(
            title="Choose a backup to separate",
            filetypes=[("Sega CD backup RAM", "*.brm"), ("All files", "*.*")],
        )
        if path:
            self.import_path(path)

    def ask_existing_save(self, save, existing, source):
        dialog = tk.Toplevel(self)
        dialog.title("Save already in the library")
        dialog.configure(bg=PANEL)
        dialog.transient(self)
        dialog.resizable(False, False)
        choice = {"action": "cancel", "target": None}

        tk.Label(
            dialog,
            text=f"{save.display_name} is already in the save library, and the copy in {source} is different.",
            fg=WHITE,
            bg=PANEL,
            wraplength=520,
            justify="left",
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w", padx=16, pady=(16, 8))
        tk.Label(
            dialog,
            text="Replace an existing library file, or keep it and save this copy as a new version. "
            "New versions are named like "
            + f"{safe_name(save.name)}__v002{SAVE_EXT}. "
            "The version suffix stays in the library filename and is not written into the save name on the console.",
            fg=CREAM,
            bg=PANEL,
            wraplength=520,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 8))

        tk.Label(dialog, text="Existing versions", fg=AMBER, bg=PANEL, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=16)
        versions = tk.Listbox(dialog, height=min(6, max(2, len(existing))), width=110, exportselection=False)
        for path, stored in existing:
            source_name = stored.source.split(" / ")[0]
            versions.insert("end", f"{path.name}    {stored.blocks} blocks    from {source_name}")
        versions.selection_set(0)
        versions.pack(fill="x", padx=16, pady=(4, 10))

        def finish(action):
            choice["action"] = action
            if action == "replace":
                selected = versions.curselection()
                index = selected[0] if selected else 0
                choice["target"] = existing[index][0]
            dialog.destroy()

        buttons = tk.Frame(dialog, bg=PANEL)
        buttons.pack(fill="x", padx=16, pady=(0, 16))
        ttk.Button(buttons, text="Replace selected version", command=lambda: finish("replace")).pack(side="left")
        ttk.Button(buttons, text="Save new version", command=lambda: finish("new")).pack(side="left", padx=8)
        ttk.Button(buttons, text="Skip this save", command=lambda: finish("skip")).pack(side="left")
        ttk.Button(buttons, text="Cancel import", command=lambda: finish("cancel")).pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", lambda: finish("cancel"))
        dialog.update_idletasks()
        dialog.grab_set()
        dialog.wait_window()
        return choice["action"], choice["target"]

    def import_path(self, path):
        try:
            result = extract_to_library(path, LIBRARY, decide=self.ask_existing_save)
        except Exception as exc:
            messagebox.showerror("Save library", str(exc))
            return
        self.refresh_library()
        parts = [f"Separated saves from {Path(path).name}."]
        if result["added"]:
            parts.append(f"Added {len(result['added'])}.")
        if result["replaced"]:
            parts.append("Replaced " + ", ".join(item.name for item in result["replaced"]) + ".")
        if result["versions"]:
            parts.append("Saved new versions: " + ", ".join(item.name for item in result["versions"]) + ".")
        if result["unchanged"]:
            parts.append("Already in the library: " + ", ".join(result["unchanged"]) + ".")
        if result["skipped"]:
            parts.append("Skipped: " + ", ".join(result["skipped"]) + ".")
        if result["cancelled"]:
            parts.append("The rest of the import was cancelled.")
        self.library_status.set(" ".join(parts) + " " + self.library_status.get())

    def selected_saves(self):
        selected = [self.library_items[key] for key in self.tree.get_children() if key in self.checked]
        if not selected:
            messagebox.showinfo("Save library", "Check at least one save.")
            return None
        try:
            image = build_image(selected, self.memory_size)
        except Exception as exc:
            messagebox.showerror("Save library", str(exc))
            return None
        return selected, image

    def create_set(self):
        result = self.selected_saves()
        if not result:
            return
        selected, image = result
        path = filedialog.asksaveasfilename(
            title="Save the new RAM set",
            defaultextension=".brm",
            initialfile="ram-set.brm",
            filetypes=[("Sega CD backup RAM", "*.brm"), ("All files", "*.*")],
        )
        if not path:
            return
        Path(path).write_bytes(image)
        names = ", ".join(save.name.decode("ascii", "replace").rstrip() for save in selected)
        self.library_status.set(f"Created {path} with: {names}")

    def upload_set(self):
        result = self.selected_saves()
        if not result:
            return
        selected, image = result
        names = ", ".join(save.name.decode("ascii", "replace").rstrip() for save in selected)
        warning = (
            f"This replaces the console's internal backup RAM with a {len(image) // 1024} KB image containing the selected saves:\n\n"
            + names
            + "\n\nSaves that are only on the console and are not in this selection will no longer be on the console. "
            "Keep them in the library or in a backup first."
        )
        if len(image) == 32768:
            warning += "\n\nThe 32 KB setting is for an FM18W08 mod whose BIOS and address wiring expose the full 32 KB."
        if not messagebox.askyesno(
            "Upload selected set",
            warning + "\n\nContinue?",
        ):
            return
        handle = tempfile.NamedTemporaryFile(prefix="ram-set-", suffix=".brm", delete=False)
        handle.write(image)
        handle.close()
        self.write_image(handle.name)


if __name__ == "__main__":
    App().mainloop()
