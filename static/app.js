const form = document.querySelector("#chatForm");
const queryInput = document.querySelector("#queryInput");
const employeeInput = document.querySelector("#employeeInput");
const historyBox = document.querySelector("#historyBox");
const employeeBox = document.querySelector("#employeeBox");
const sessionBox = document.querySelector("#sessionBox");
const lastStatusBox = document.querySelector("#lastStatusBox");
const submitButton = document.querySelector("#submitButton");
const healthDot = document.querySelector("#healthDot");
const healthText = document.querySelector("#healthText");
const exampleButtons = document.querySelectorAll("[data-query]");

let sessionId = "";
let hasHistory = false;

function setBusy(isBusy) {
  submitButton.disabled = isBusy;
  submitButton.textContent = isBusy ? "处理中..." : "发送";
}

function addMessage(role, text) {
  if (!hasHistory) {
    historyBox.innerHTML = "";
    hasHistory = true;
  }

  const item = document.createElement("div");
  item.className = `message ${role}`;

  const label = document.createElement("div");
  label.className = "message-label";
  label.textContent = role === "user" ? "员工" : "Agent";

  const body = document.createElement("div");
  body.className = "message-body";
  body.textContent = text;

  item.append(label, body);
  historyBox.appendChild(item);
  historyBox.scrollTop = historyBox.scrollHeight;
}

async function checkHealth() {
  try {
    const response = await fetch("/api/health");
    const data = await response.json();
    healthDot.classList.remove("bad");
    healthDot.classList.add("ok");
    healthText.textContent = data.router_llm_configured
      ? "服务正常：API、Route Agent、LangGraph 和 MCP 已就绪"
      : "服务已启动，但 Router LLM Key 未配置";
  } catch (error) {
    healthDot.classList.remove("ok");
    healthDot.classList.add("bad");
    healthText.textContent = "服务不可用，请先启动 MCP、Route Agent 和 API";
  }
}

async function sendQuery() {
  const query = queryInput.value.trim();
  const employeeId = employeeInput.value.trim() || "E1001";
  if (!query) {
    lastStatusBox.textContent = "请输入 IT 问题";
    return;
  }

  setBusy(true);
  lastStatusBox.textContent = "处理中";
  addMessage("user", query);

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query,
        employee_id: employeeId,
        session_id: sessionId,
      }),
    });

    const data = await response.json();
    if (data.session_id) {
      sessionId = data.session_id;
    }

    addMessage("agent", data.answer || "暂无回复。");
    employeeBox.textContent = employeeId;
    sessionBox.textContent = sessionId || "未创建";
    lastStatusBox.textContent = data.status === "success" ? "成功" : "失败";
    queryInput.value = "";
  } catch (error) {
    addMessage("agent", `请求失败：${String(error.message || error)}`);
    lastStatusBox.textContent = "请求失败";
  } finally {
    setBusy(false);
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  sendQuery();
});

exampleButtons.forEach((button) => {
  button.addEventListener("click", () => {
    queryInput.value = button.dataset.query || "";
    queryInput.focus();
  });
});

employeeInput.addEventListener("input", () => {
  employeeBox.textContent = employeeInput.value.trim() || "E1001";
});

checkHealth();
