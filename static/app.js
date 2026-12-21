const $ = (selector) => document.querySelector(selector);
const views = ["command", "monitor", "tasks", "memory", "activity"];
let refreshTimer;
let toastTimer;

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || `Request failed (${response.status}).`);
  return body;
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 3200);
}

function setView(name) {
  document.querySelectorAll(".nav-item").forEach((button) => {
    button.classList.toggle("active", button.dataset.view === name);
  });
  views.forEach((view) => $(`#view-${view}`).classList.toggle("active", view === name));
  $("#page-title").textContent = {
    command: "Command center",
    monitor: "System monitor",
    tasks: "Task operations",
    memory: "Memory",
    activity: "Activity log",
  }[name];
}

function setMetric(valueSelector, barSelector, value) {
  const label = $(valueSelector);
  const bar = $(barSelector);
  if (typeof value !== "number" || !Number.isFinite(value)) {
    label.textContent = "Unavailable";
    bar.style.width = "0";
    return;
  }
  const clamped = Math.max(0, Math.min(100, value));
  label.textContent = `${Math.round(clamped)}%`;
  bar.style.width = `${clamped}%`;
}

function setTile(id, text) {
  $(`#${id}`).textContent = text;
}

function renderSystem(system) {
  setMetric("#cpu-value", "#cpu-bar", system.cpu_percent);
  setMetric("#memory-value", "#memory-bar", system.memory_percent);
  setMetric("#storage-value", "#storage-bar", system.disk_percent);
  setTile("platform", system.platform || "Platform information unavailable");
  setTile("process-count", system.process_count == null ? "Process count unavailable" : `${system.process_count} processes`);
  setTile("monitor-cpu", system.cpu_percent == null ? "Unavailable" : `${Math.round(system.cpu_percent)}%`);
  setTile("monitor-memory", system.memory_percent == null ? "Unavailable" : `${Math.round(system.memory_percent)}%`);
  setTile("monitor-storage", system.disk_percent == null ? "Unavailable" : `${Math.round(system.disk_percent)}%`);
  setTile("monitor-temp", system.temperature_available ? `${system.temperature_c} °C` : "Unavailable");
  setTile("monitor-gpu", system.gpu_available ? `${system.gpu_percent}%` : "Unavailable");
  setTile("monitor-processes", system.process_count == null ? "Unavailable" : String(system.process_count));
  setTile("monitor-processor", system.processor || "Processor information unavailable");
  const alerts = [];
  if (system.cpu_percent > 90) alerts.push("CPU utilization is high.");
  if (system.memory_percent > 90) alerts.push("Memory utilization is high.");
  if (system.disk_percent > 90) alerts.push("Storage utilization is high.");
  if (system.temperature_available && system.temperature_c > 85) alerts.push("Reported temperature is elevated.");
  const status = alerts.length ? "RESOURCE ALERT" : system.unavailable_reason ? "PARTIAL TELEMETRY" : "MONITORING ACTIVE";
  setTile("availability", [...alerts, system.unavailable_reason, "Unsupported hardware sensors remain unavailable."].filter(Boolean).join(" "));
  setTile("system-status", status);
  $("#system-status").style.color = alerts.length || system.unavailable_reason ? "#d4b87b" : "";
}

function emptyMessage(text) {
  const node = document.createElement("div");
  node.className = "empty";
  node.textContent = text;
  return node;
}

function renderTasks(tasks) {
  const list = $("#task-list");
  list.replaceChildren();
  if (!tasks.length) {
    list.append(emptyMessage("No tasks yet. Add one above to begin."));
    return;
  }
  tasks.forEach((task) => {
    const card = document.createElement("article");
    card.className = "task-card";
    const content = document.createElement("div");
    content.style.flex = "1";
    const title = document.createElement("p");
    title.textContent = task.title;
    const date = document.createElement("small");
    date.textContent = new Date(task.created_at).toLocaleString();
    const state = document.createElement("span");
    state.className = "task-state";
    state.textContent = task.status.toUpperCase();
    content.append(title, date);
    if (task.status !== "done") {
      const done = document.createElement("button");
      done.type = "button";
      done.className = "complete-task";
      done.textContent = "COMPLETE";
      done.addEventListener("click", async () => {
        try {
          await request(`/api/tasks/${encodeURIComponent(task.id)}/status`, {
            method: "POST",
            body: JSON.stringify({ status: "done" }),
          });
          await loadState();
          showToast("Task marked complete.");
        } catch (error) {
          showToast(error.message);
        }
      });
      card.append(content, done, state);
    } else {
      card.append(content, state);
    }
    list.append(card);
  });
}

function renderMemories(memories) {
  const list = $("#memory-list");
  list.replaceChildren();
  if (!memories.length) {
    list.append(emptyMessage("No memories saved. HEXED only retains notes you add here."));
    return;
  }
  memories.forEach((memory) => {
    const card = document.createElement("article");
    card.className = "memory-card";
    const content = document.createElement("div");
    const note = document.createElement("p");
    note.textContent = memory.content;
    const date = document.createElement("small");
    date.textContent = new Date(memory.created_at).toLocaleString();
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "DELETE";
    remove.addEventListener("click", async () => {
      if (!window.confirm("Delete this saved memory?")) return;
      try {
        await request(`/api/memories/${encodeURIComponent(memory.id)}`, { method: "DELETE" });
        await loadState();
        showToast("Memory deleted.");
      } catch (error) {
        showToast(error.message);
      }
    });
    content.append(note, date);
    card.append(content, remove);
    list.append(card);
  });
}

function renderActivity(activity) {
  const list = $("#activity-list");
  list.replaceChildren();
  if (!activity.length) {
    list.append(emptyMessage("No recorded activity."));
    return;
  }
  activity.forEach((entry) => {
    const row = document.createElement("article");
    row.className = "activity-row";
    const label = document.createElement("span");
    label.textContent = `${entry.action.replaceAll("_", " ")} — ${entry.detail}`;
    const date = document.createElement("small");
    date.textContent = new Date(entry.created_at).toLocaleString();
    row.append(label, date);
    list.append(row);
  });
}

async function loadState() {
  try {
    const state = await request("/api/state");
    renderSystem(state.system);
    renderTasks(state.tasks);
    renderMemories(state.memories);
    renderActivity(state.activity);
    $("#provider-select").value = state.provider === "not configured" ? "" : state.provider;
  } catch (error) {
    setTile("system-status", "CONNECTION ERROR");
    showToast(error.message);
  }
}

function appendMessage(role, text) {
  const message = document.createElement("div");
  message.className = `message ${role === "user" ? "user-message" : "hex-message"}`;
  if (role !== "user") {
    const avatar = document.createElement("span");
    avatar.className = "avatar";
    avatar.textContent = "H";
    message.append(avatar);
  }
  const content = document.createElement("p");
  content.textContent = text;
  message.append(content);
  $("#messages").append(message);
  $("#messages").scrollTop = $("#messages").scrollHeight;
}

document.querySelectorAll(".nav-item").forEach((button) => {
  button.addEventListener("click", () => setView(button.dataset.view));
});

$("#refresh").addEventListener("click", loadState);

$("#chat-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = $("#chat-input");
  const message = input.value.trim();
  if (!message) return;
  appendMessage("user", message);
  input.value = "";
  const button = $("#send-button");
  button.disabled = true;
  $("#ai-state").textContent = "THINKING";
  $("#visualizer").setAttribute("aria-label", "HEXED processing");
  try {
    const result = await request("/api/chat", {
      method: "POST",
      body: JSON.stringify({ message }),
    });
    appendMessage("assistant", result.reply);
    $("#provider-select").value = result.provider;
  } catch (error) {
    appendMessage("assistant", error.message);
  } finally {
    button.disabled = false;
    $("#ai-state").textContent = "STANDBY";
    $("#visualizer").setAttribute("aria-label", "HEXED idle visualizer");
  }
});

$("#task-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = $("#task-input");
  try {
    await request("/api/tasks", { method: "POST", body: JSON.stringify({ title: input.value }) });
    input.value = "";
    await loadState();
    showToast("Task added to your operations list.");
  } catch (error) {
    showToast(error.message);
  }
});

$("#memory-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = $("#memory-input");
  try {
    await request("/api/memories", { method: "POST", body: JSON.stringify({ content: input.value }) });
    input.value = "";
    await loadState();
    showToast("Memory saved locally.");
  } catch (error) {
    showToast(error.message);
  }
});

$("#provider-select").addEventListener("change", async (event) => {
  const provider = event.target.value;
  if (!provider) return;
  try {
    await request("/api/provider", {
      method: "POST",
      body: JSON.stringify({ provider }),
    });
    showToast(`${provider} selected. Configure its API key in the environment if required.`);
  } catch (error) {
    showToast(error.message);
    await loadState();
  }
});

loadState();
refreshTimer = setInterval(loadState, 7000);
window.addEventListener("beforeunload", () => clearInterval(refreshTimer));
