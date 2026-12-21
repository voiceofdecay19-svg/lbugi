import os
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from . import providers, system_info
from .credentials import CredentialStore
from .store import Store


BG = "#0b0b13"
PANEL = "#151521"
FG = "#efedf7"
MUTED = "#a09db0"
PURPLE = "#b69aff"


class HexedDesktop:
    def __init__(self, root):
        self.root = root
        self.root.title("HEXED — Personal AI")
        self.root.geometry("940x720")
        self.root.minsize(720, 560)
        self.root.configure(bg=BG)
        self.store = Store()
        self.credentials = CredentialStore()
        self.results = queue.Queue()
        self.busy = False

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(16, 9))
        style.map("TNotebook.Tab", background=[("selected", "#29233a")], foreground=[("selected", FG)])
        style.configure("TCombobox", fieldbackground=PANEL, background=PANEL, foreground=FG, arrowcolor=PURPLE)

        self._build_header()
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=22, pady=(0, 14))
        self.chat_tab = self._make_tab("Conversation")
        self.tasks_tab = self._make_tab("Tasks")
        self.memory_tab = self._make_tab("Memory")
        self.system_tab = self._make_tab("System")
        self._build_chat()
        self._build_tasks()
        self._build_memory()
        self._build_system()
        self._load_conversation()
        self._refresh_tasks()
        self._refresh_memories()
        self._refresh_system()
        self.root.after(150, self._check_results)
        self.root.after(3000, self._periodic_system_refresh)

    def _build_header(self):
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=25, pady=(21, 17))
        tk.Label(header, text="HEXED", bg=BG, fg=FG, font=("Segoe UI", 21, "bold")).pack(side="left")
        tk.Label(header, text="PERSONAL AI", bg=BG, fg=PURPLE, font=("Consolas", 9)).pack(side="left", padx=(13, 0), pady=(8, 0))
        self.status = tk.Label(header, text="DESKTOP · READY", bg=BG, fg="#7fdbac", font=("Consolas", 9))
        self.status.pack(side="right", pady=(8, 0))

    def _make_tab(self, title):
        frame = tk.Frame(self.tabs, bg=BG)
        self.tabs.add(frame, text=title)
        return frame

    def _card(self, parent, **kwargs):
        return tk.Frame(parent, bg=PANEL, padx=16, pady=14, **kwargs)

    @staticmethod
    def _label(parent, text, **kwargs):
        return tk.Label(parent, text=text, bg=PANEL, fg=FG, **kwargs)

    def _build_chat(self):
        settings = self._card(self.chat_tab)
        settings.pack(fill="x", padx=2, pady=(14, 10))
        tk.Label(settings, text="AI PROVIDER", bg=PANEL, fg=MUTED, font=("Consolas", 9)).grid(row=0, column=0, sticky="w")
        self.provider_var = tk.StringVar(value=self.store.get_provider() or "openai")
        self.provider_box = ttk.Combobox(
            settings, textvariable=self.provider_var, state="readonly",
            values=providers.SUPPORTED_PROVIDERS, width=17,
        )
        self.provider_box.grid(row=1, column=0, sticky="w", pady=(7, 0))
        self.provider_box.bind("<<ComboboxSelected>>", self._provider_changed)

        tk.Label(settings, text="API KEY (SAVED ENCRYPTED ON WINDOWS)", bg=PANEL, fg=MUTED, font=("Consolas", 9)).grid(
            row=0, column=1, sticky="w", padx=(20, 0)
        )
        key_row = tk.Frame(settings, bg=PANEL)
        key_row.grid(row=1, column=1, sticky="ew", padx=(20, 0), pady=(5, 0))
        self.key_var = tk.StringVar()
        self.key_entry = tk.Entry(
            key_row, textvariable=self.key_var, show="•", bg="#0d0d16", fg=FG,
            insertbackground=FG, relief="flat", font=("Segoe UI", 10),
        )
        self.key_entry.pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 8))
        tk.Button(
            key_row, text="SAVE KEY", command=self._save_key, bg="#35284d", fg="#e1d4ff",
            activebackground="#493664", activeforeground=FG, relief="flat", padx=12, pady=6,
        ).pack(side="right")
        self.key_status = tk.Label(settings, text="", bg=PANEL, fg="#7fdbac", font=("Segoe UI", 9))
        self.key_status.grid(row=2, column=1, sticky="w", padx=(20, 0), pady=(5, 0))
        settings.grid_columnconfigure(1, weight=1)
        self._update_key_status()

        chat = self._card(self.chat_tab)
        chat.pack(fill="both", expand=True, padx=2, pady=(0, 10))
        tk.Label(chat, text="CONVERSATION", bg=PANEL, fg=MUTED, font=("Consolas", 9)).pack(anchor="w", pady=(0, 9))
        self.transcript = tk.Text(
            chat, bg="#10101a", fg=FG, insertbackground=FG, relief="flat",
            wrap="word", font=("Segoe UI", 10), padx=12, pady=10, state="disabled",
        )
        self.transcript.pack(fill="both", expand=True)
        self.transcript.tag_configure("user", foreground="#c9b4ff", spacing1=10, spacing3=8)
        self.transcript.tag_configure("hex", foreground="#e7e4f0", spacing1=10, spacing3=12)
        composer = tk.Frame(chat, bg=PANEL)
        composer.pack(fill="x", pady=(10, 0))
        self.message_var = tk.StringVar()
        self.message_entry = tk.Entry(
            composer, textvariable=self.message_var, bg="#0d0d16", fg=FG,
            insertbackground=FG, relief="flat", font=("Segoe UI", 11),
        )
        self.message_entry.pack(side="left", fill="x", expand=True, ipady=9, padx=(0, 10))
        self.message_entry.bind("<Return>", self._send)
        self.send_button = tk.Button(
            composer, text="SEND  ↗", command=self._send, bg="#7653bd", fg="white",
            activebackground="#8d69d4", relief="flat", padx=17, pady=8,
        )
        self.send_button.pack(side="right")
        self.message_entry.focus_set()

    def _build_tasks(self):
        card = self._card(self.tasks_tab)
        card.pack(fill="both", expand=True, padx=2, pady=14)
        tk.Label(card, text="YOUR TASKS", bg=PANEL, fg=MUTED, font=("Consolas", 9)).pack(anchor="w")
        row = tk.Frame(card, bg=PANEL)
        row.pack(fill="x", pady=(12, 10))
        self.task_var = tk.StringVar()
        entry = tk.Entry(row, textvariable=self.task_var, bg="#0d0d16", fg=FG, insertbackground=FG, relief="flat")
        entry.pack(side="left", fill="x", expand=True, ipady=9, padx=(0, 8))
        entry.bind("<Return>", self._add_task)
        tk.Button(row, text="ADD TASK", command=self._add_task, bg="#35284d", fg="#e1d4ff", relief="flat", padx=14, pady=7).pack(side="right")
        self.task_list = tk.Listbox(card, bg="#10101a", fg=FG, selectbackground="#493664", relief="flat", font=("Segoe UI", 10))
        self.task_list.pack(fill="both", expand=True)
        tk.Button(card, text="MARK SELECTED COMPLETE", command=self._complete_task, bg="#173629", fg="#a6e8c1", relief="flat", padx=12, pady=7).pack(anchor="e", pady=(10, 0))

    def _build_memory(self):
        card = self._card(self.memory_tab)
        card.pack(fill="both", expand=True, padx=2, pady=14)
        tk.Label(card, text="NOTES YOU CHOOSE TO REMEMBER", bg=PANEL, fg=MUTED, font=("Consolas", 9)).pack(anchor="w")
        row = tk.Frame(card, bg=PANEL)
        row.pack(fill="x", pady=(12, 10))
        self.memory_var = tk.StringVar()
        entry = tk.Entry(row, textvariable=self.memory_var, bg="#0d0d16", fg=FG, insertbackground=FG, relief="flat")
        entry.pack(side="left", fill="x", expand=True, ipady=9, padx=(0, 8))
        entry.bind("<Return>", self._add_memory)
        tk.Button(row, text="SAVE NOTE", command=self._add_memory, bg="#35284d", fg="#e1d4ff", relief="flat", padx=14, pady=7).pack(side="right")
        self.memory_list = tk.Listbox(card, bg="#10101a", fg=FG, selectbackground="#493664", relief="flat", font=("Segoe UI", 10))
        self.memory_list.pack(fill="both", expand=True)
        tk.Button(card, text="DELETE SELECTED NOTE", command=self._delete_memory, bg="#40232a", fg="#f0b5c2", relief="flat", padx=12, pady=7).pack(anchor="e", pady=(10, 0))

    def _build_system(self):
        card = self._card(self.system_tab)
        card.pack(fill="both", expand=True, padx=2, pady=14)
        tk.Label(card, text="LOCAL READ-ONLY SYSTEM STATUS", bg=PANEL, fg=MUTED, font=("Consolas", 9)).pack(anchor="w")
        self.system_text = tk.Text(card, bg="#10101a", fg=FG, relief="flat", font=("Consolas", 11), padx=15, pady=15, state="disabled")
        self.system_text.pack(fill="both", expand=True, pady=(12, 0))

    def _write_transcript(self, speaker, message):
        self.transcript.configure(state="normal")
        tag = "user" if speaker == "You" else "hex"
        self.transcript.insert("end", f"{speaker}\n{message.strip()}\n\n", tag)
        self.transcript.see("end")
        self.transcript.configure(state="disabled")

    def _load_conversation(self):
        history = self.store.recent_messages()
        if not history:
            self._write_transcript("HEXED", "Good day. HEX is ready. Select an AI provider and add its API key to begin.")
            return
        for item in history:
            self._write_transcript("You" if item["role"] == "user" else "HEXED", item["content"])

    def _provider_changed(self, _event=None):
        provider = self.provider_var.get()
        self.store.set_provider(provider)
        self._update_key_status()

    def _update_key_status(self):
        provider = self.provider_var.get()
        if provider == "ollama":
            self.key_status.configure(text="Ollama runs locally; no API key is required.")
        elif self.credentials.has(provider):
            if os.name == "nt":
                self.key_status.configure(text="A key is saved securely on this Windows account.")
            else:
                self.key_status.configure(text="A key is set for this session.")
        elif os.environ.get(providers.KEYS.get(provider, providers.PROVIDERS.get(provider, (None, None, None))[1] or "")):
            self.key_status.configure(text="Using the key configured in your environment.")
        else:
            self.key_status.configure(text="No key saved for this provider yet.")

    def _save_key(self):
        provider = self.provider_var.get()
        if provider == "ollama":
            messagebox.showinfo("Local provider", "Ollama runs locally and does not need an API key.", parent=self.root)
            return
        value = self.key_var.get()
        if not value.strip():
            messagebox.showinfo("API key", "Paste the provider key in the field first.", parent=self.root)
            return
        try:
            self.credentials.set(provider, value)
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not save key", str(error), parent=self.root)
            return
        self.key_var.set("")
        self._update_key_status()

    def _send(self, _event=None):
        if self.busy:
            return "break"
        message = self.message_var.get().strip()
        if not message:
            return "break"
        provider = self.provider_var.get()
        self.message_var.set("")
        self.store.add_message("user", message)
        self._write_transcript("You", message)
        history = self.store.recent_messages()
        api_key = self.credentials.get(provider)
        key_name = providers.KEYS.get(provider) or providers.PROVIDERS.get(provider, (None, None, None))[1]
        if not api_key and key_name:
            api_key = os.environ.get(key_name)
        self.busy = True
        self.status.configure(text="THINKING…", fg=PURPLE)
        self.send_button.configure(state="disabled")
        threading.Thread(
            target=self._ask_provider,
            args=(history, provider, api_key),
            daemon=True,
        ).start()
        return "break"

    def _ask_provider(self, history, provider, api_key):
        try:
            result = providers.complete(history, provider, api_key)
            self.results.put(("success", result))
        except Exception as error:
            self.results.put(("error", str(error)))

    def _check_results(self):
        try:
            while True:
                kind, result = self.results.get_nowait()
                self.busy = False
                self.send_button.configure(state="normal")
                self.status.configure(text="DESKTOP · READY", fg="#7fdbac")
                if kind == "success":
                    reply = result["text"]
                    self.store.add_message("assistant", reply)
                    self._write_transcript("HEXED", reply)
                else:
                    self._write_transcript("HEXED", f"I couldn't complete that request: {result}")
        except queue.Empty:
            pass
        self.root.after(150, self._check_results)

    def _add_task(self, _event=None):
        title = self.task_var.get().strip()
        if title:
            try:
                self.store.add_task(title)
                self.task_var.set("")
                self._refresh_tasks()
            except ValueError as error:
                messagebox.showerror("Task", str(error), parent=self.root)
        return "break"

    def _refresh_tasks(self):
        tasks = self.store.list_tasks()
        self._tasks = tasks
        self.task_list.delete(0, "end")
        for task in tasks:
            mark = "✓" if task["status"] == "done" else "○"
            self.task_list.insert("end", f"{mark}  {task['title']}")

    def _complete_task(self):
        selection = self.task_list.curselection()
        if not selection:
            return
        task = self._tasks[selection[0]]
        if self.store.set_task_status(task["id"], "done"):
            self._refresh_tasks()

    def _add_memory(self, _event=None):
        content = self.memory_var.get().strip()
        if content:
            try:
                self.store.add_memory(content)
                self.memory_var.set("")
                self._refresh_memories()
            except ValueError as error:
                messagebox.showerror("Memory", str(error), parent=self.root)
        return "break"

    def _refresh_memories(self):
        self._memories = self.store.list_memories()
        self.memory_list.delete(0, "end")
        for memory in self._memories:
            self.memory_list.insert("end", memory["content"].replace("\n", " ")[:160])

    def _delete_memory(self):
        selection = self.memory_list.curselection()
        if selection and self.store.delete_memory(self._memories[selection[0]]["id"]):
            self._refresh_memories()

    def _refresh_system(self):
        data = system_info.snapshot()
        lines = [
            f"Platform:          {data['platform']}",
            f"Processor:         {data['processor']}",
            f"CPU utilization:   {self._percent(data['cpu_percent'])}",
            f"Memory utilization:{self._percent(data['memory_percent'], prefix=' ')}",
            f"Storage use:       {self._percent(data['disk_percent'])}",
            f"CPU temperature:   {str(data['temperature_c']) + ' °C' if data['temperature_available'] else 'Unavailable'}",
            f"GPU utilization:   {str(data['gpu_percent']) + '%' if data['gpu_available'] else 'Unavailable'}",
            f"Processes:         {data['process_count'] if data['process_count'] is not None else 'Unavailable'}",
            "",
            data.get("unavailable_reason") or "Unsupported hardware sensors are reported as unavailable.",
        ]
        self.system_text.configure(state="normal")
        self.system_text.delete("1.0", "end")
        self.system_text.insert("1.0", "\n".join(lines))
        self.system_text.configure(state="disabled")

    @staticmethod
    def _percent(value, prefix=""):
        return f"{prefix}{round(value)}%" if isinstance(value, (int, float)) else "Unavailable"

    def _periodic_system_refresh(self):
        if self.tabs.index(self.tabs.select()) == 3:
            self._refresh_system()
        self.root.after(3000, self._periodic_system_refresh)


def run():
    root = tk.Tk()
    try:
        HexedDesktop(root)
    except (OSError, ValueError) as error:
        messagebox.showerror("HEXED could not start", str(error), parent=root)
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    run()
