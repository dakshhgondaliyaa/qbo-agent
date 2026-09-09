const log = document.getElementById("log");
const form = document.getElementById("chat-form");
const input = document.getElementById("message");
const btn = document.getElementById("send-btn");

function scrollToBottom() {
  log.scrollTop = log.scrollHeight;
}

function addMessage(text, cls) {
  const div = document.createElement("div");
  div.className = `msg ${cls}`;
  
  const content = document.createElement("div");
  content.className = "msg-content";
  content.textContent = text;
  
  div.appendChild(content);
  log.appendChild(div);
  scrollToBottom();
  return div;
}

function showTypingIndicator() {
  const div = document.createElement("div");
  div.className = "msg agent typing-msg";
  div.id = "typing-indicator";
  
  const indicator = document.createElement("div");
  indicator.className = "typing-indicator";
  
  for(let i=0; i<3; i++) {
    const dot = document.createElement("div");
    dot.className = "dot";
    indicator.appendChild(dot);
  }
  
  div.appendChild(indicator);
  log.appendChild(div);
  scrollToBottom();
}

function hideTypingIndicator() {
  const indicator = document.getElementById("typing-indicator");
  if (indicator) {
    indicator.remove();
  }
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const message = input.value.trim();
  if (!message) return;

  addMessage(message, "user");
  input.value = "";
  input.disabled = true;
  btn.disabled = true;

  showTypingIndicator();

  try {
    const resp = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message }),
    });
    
    hideTypingIndicator();
    
    if (!resp.ok) throw new Error(`Server error: ${resp.status}`);
    const data = await resp.json();
    addMessage(data.reply, "agent");
  } catch (err) {
    hideTypingIndicator();
    addMessage(`Error: ${err.message}`, "error");
  } finally {
    input.disabled = false;
    btn.disabled = false;
    input.focus();
  }
});
