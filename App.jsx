import React, { useEffect, useRef, useState } from "react";

const API_URL =
  import.meta.env.VITE_API_URL ||
  (import.meta.env.PROD
    ? ""
    : `${window.location.protocol}//${window.location.hostname}:8000`);
const apiFetch = (path, options = {}) =>
  fetch(`${API_URL}${path}`, { ...options, credentials: "include" });

const AGENTS = [
  { id: "nova", name: "Nova", role: "General AI", plan: "free", icon: "N" },
  { id: "scribe", name: "Scribe", role: "Writing", plan: "spark", icon: "S" },
  { id: "scholar", name: "Scholar", role: "Study", plan: "spark", icon: "Sc" },
  { id: "cipher", name: "Cipher", role: "Code", plan: "pro", icon: "C" },
  { id: "vision", name: "Vision", role: "Image/PDF", plan: "ultra", icon: "V" },
];

const TOOLS = [
  ["chat", "Chat"],
  ["writing", "Writing"],
  ["study", "Study"],
  ["code", "Code"],
];

const STARTER_PROMPTS = {
  chat: ["Explain a tricky idea simply", "Help me plan my week", "Brainstorm a fresh idea"],
  writing: ["Draft a polished email", "Translate this into Hindi", "Improve my writing"],
  study: ["Explain photosynthesis simply", "Quiz me on history", "Help me revise a topic"],
  code: ["Review my code", "Explain an API simply", "Help me debug an error"],
};

export default function App() {
  const [theme, setTheme] = useState(
    () => localStorage.getItem("theme") || "dark",
  );
  const [conversations, setConversations] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [activeTool, setActiveTool] = useState("chat");
  const [responseLanguage, setResponseLanguage] = useState("auto");
  const [attachment, setAttachment] = useState(null);
  const [listening, setListening] = useState(false);
  const [showSplash, setShowSplash] = useState(true);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [installPrompt, setInstallPrompt] = useState(null);
  const [showInstallHelp, setShowInstallHelp] = useState(false);
  const [activeAgent, setActiveAgent] = useState("nova");
  const [subscription, setSubscription] = useState({ plan: "free", active: false });
  const [plans, setPlans] = useState([]);
  const [billingCycle, setBillingCycle] = useState("monthly");
  const [showPlans, setShowPlans] = useState(false);
  const [showAdmin, setShowAdmin] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const [adminPassword, setAdminPassword] = useState("");
  const [adminSettings, setAdminSettings] = useState({
    model: "gemini-2.5-flash",
    common_instructions: "",
    response_language: "auto",
    tool_instructions: {},
    agent_instructions: {},
  });
  const [adminError, setAdminError] = useState("");
  const [adminSaved, setAdminSaved] = useState(false);
  const bottomRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    const timer = window.setTimeout(() => setShowSplash(false), 2200);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (!mobileMenuOpen) return undefined;
    const closeOnEscape = (event) => {
      if (event.key === "Escape") setMobileMenuOpen(false);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [mobileMenuOpen]);

  useEffect(() => {
    const captureInstallPrompt = (event) => {
      event.preventDefault();
      setInstallPrompt(event);
    };
    const clearInstallPrompt = () => setInstallPrompt(null);
    window.addEventListener("beforeinstallprompt", captureInstallPrompt);
    window.addEventListener("appinstalled", clearInstallPrompt);
    return () => {
      window.removeEventListener("beforeinstallprompt", captureInstallPrompt);
      window.removeEventListener("appinstalled", clearInstallPrompt);
    };
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("theme", theme);
  }, [theme]);

  useEffect(() => {
    loadConversations();
    loadSubscription();
    loadPlans();
  }, []);

  async function loadPlans() {
    try {
      const response = await apiFetch("/api/plans");
      if (response.ok) setPlans((await response.json()).plans);
    } catch {
      setError("Plans load nahi ho paaye.");
    }
  }

  async function loadSubscription() {
    try {
      const response = await apiFetch("/api/subscription");
      if (response.ok) setSubscription(await response.json());
    } catch {
      setError("Subscription status load nahi ho paaya.");
    }
  }

  async function openAdminPanel() {
    setMobileMenuOpen(false);
    setShowAdmin(true);
    setAdminError("");
    try {
      const response = await apiFetch("/api/admin/settings");
      if (response.status === 401) {
        setIsAdmin(false);
        return;
      }
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Owner settings load nahi hue.");
      setAdminSettings(data);
      setIsAdmin(true);
    } catch (adminLoadError) {
      setAdminError(adminLoadError.message);
    }
  }

  async function loginAdmin(event) {
    event.preventDefault();
    setAdminError("");
    try {
      const response = await apiFetch("/api/admin/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: adminPassword }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Owner login nahi hua.");
      setAdminPassword("");
      await openAdminPanel();
    } catch (loginError) {
      setAdminError(loginError.message);
    }
  }

  async function saveAdminSettings(event) {
    event.preventDefault();
    setAdminError("");
    setAdminSaved(false);
    try {
      const response = await apiFetch("/api/admin/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(adminSettings),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Settings save nahi hui.");
      setAdminSettings(data);
      setAdminSaved(true);
    } catch (saveError) {
      setAdminError(saveError.message);
    }
  }

  async function logoutAdmin() {
    try {
      await apiFetch("/api/admin/logout", { method: "POST" });
    } catch {
      setAdminError("Logout ke liye server se connect nahi hua.");
      return;
    }
    setIsAdmin(false);
    setShowAdmin(false);
  }

  async function installApp() {
    if (!installPrompt) {
      setShowInstallHelp(true);
      return;
    }
    await installPrompt.prompt();
    await installPrompt.userChoice;
    setInstallPrompt(null);
  }

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  async function loadConversations() {
    try {
      const response = await apiFetch("/api/conversations");
      if (!response.ok) throw new Error();
      setConversations(await response.json());
    } catch {
      setError("Chat history load nahi ho paayi.");
    }
  }

  async function openConversation(id) {
    setError("");
    try {
      const response = await apiFetch(`/api/conversations/${id}/messages`);
      if (!response.ok) throw new Error();
      setConversationId(id);
      setMessages(await response.json());
      setMobileMenuOpen(false);
    } catch {
      setError("Chat open nahi ho paayi.");
    }
  }

  function startNewChat() {
    setConversationId(null);
    setMessages([]);
    setError("");
    setMobileMenuOpen(false);
  }

  function choosePrompt(prompt) {
    setInput(prompt);
    inputRef.current?.focus();
  }

  function selectAgent(agent) {
    setMobileMenuOpen(false);
    if (agent.plan !== "free") {
      const rank = { free: 0, spark: 1, pro: 2, ultra: 3 };
      const userPlan = rank[subscription.plan] || 0;
      if (!subscription.active || userPlan < rank[agent.plan]) {
        setShowPlans(true);
        return;
      }
    }
    setActiveAgent(agent.id);
  }

  function selectTool(toolId) {
    setActiveTool(toolId);
    setMobileMenuOpen(false);
  }

  async function deleteConversation(id) {
    try {
      const response = await apiFetch(`/api/conversations/${id}`, {
        method: "DELETE",
      });
      if (!response.ok) throw new Error();
      if (conversationId === id) startNewChat();
      setMobileMenuOpen(false);
      await loadConversations();
    } catch {
      setError("Chat delete nahi hui.");
    }
  }

  async function sendMessage(event) {
    event.preventDefault();
    const message = input.trim();
    if ((!message && !attachment) || loading) return;

    setError("");
    setLoading(true);
    setInput("");
    setMessages((current) => [
      ...current,
      {
        role: "user",
        content: message || `Attached: ${attachment?.name}`,
      },
    ]);

    try {
      let response;
      if (attachment) {
        const form = new FormData();
        if (conversationId) form.append("conversation_id", conversationId);
        form.append("message", message);
        form.append("tool", activeTool);
        form.append("agent", activeAgent);
        form.append("response_language", responseLanguage);
        form.append("file", attachment);
        response = await apiFetch("/api/chat/upload", {
          method: "POST",
          body: form,
        });
      } else {
        response = await apiFetch("/api/chat", {
          method: "POST",
          body: JSON.stringify({
            conversation_id: conversationId,
            message,
            tool: activeTool,
            agent: activeAgent,
            response_language: responseLanguage,
          }),
          headers: {
            "Content-Type": "application/json",
          },
        });
      }
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "AI se connect nahi ho paaya.");

      setConversationId(data.conversation_id);
      setMessages((current) => [
        ...current,
        { role: "assistant", content: data.answer },
      ]);
      await loadConversations();
    } catch (sendError) {
      setError(sendError.message);
    } finally {
      setAttachment(null);
      setLoading(false);
    }
  }

  function startVoiceInput() {
    const SpeechRecognition =
      window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setError("Voice input is browser mein supported nahi hai.");
      return;
    }

    const recognition = new SpeechRecognition();
    recognition.lang = "hi-IN";
    recognition.interimResults = false;
    recognition.onstart = () => setListening(true);
    recognition.onend = () => setListening(false);
    recognition.onerror = () =>
      setError("Mic se awaaz capture nahi hui. Permission check karein.");
    recognition.onresult = (event) => {
      setInput((current) =>
        `${current}${current ? " " : ""}${event.results[0][0].transcript}`,
      );
    };
    recognition.start();
  }

  function speakLatestAnswer() {
    if (!("speechSynthesis" in window)) {
      setError("Read-aloud is browser mein supported nahi hai.");
      return;
    }
    const latest = [...messages].reverse().find((item) => item.role === "assistant");
    if (!latest) return;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(latest.content));
  }

  return (
    <>
      {showSplash && (
        <div className="brand-splash" role="dialog" aria-label="RUDE AI">
          <div className="brand-mark">R</div>
          <h1>RUDE AI</h1>
          <p>Made by Rudra Pratap Singh</p>
        </div>
      )}
      <main className="app-shell">
      {mobileMenuOpen && (
        <button
          className="mobile-sidebar-backdrop"
          onClick={() => setMobileMenuOpen(false)}
          aria-label="Close navigation menu"
        />
      )}
      <aside className={`sidebar ${mobileMenuOpen ? "mobile-open" : ""}`}>
        <div className="brand-row">
          <div>
            <div className="brand-lockup">
              <span className="brand-symbol">R</span>
              <span>
                <h1>RUDE AI</h1>
                <small>YOUR AI WORKSPACE</small>
              </span>
            </div>
          </div>
          <button
            className="icon-button"
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            aria-label="Toggle color theme"
          >
            {theme === "dark" ? "☀" : "☾"}
          </button>
        </div>

        <button className="plan-button" onClick={() => { setShowPlans(true); setMobileMenuOpen(false); }}>
          <span>{subscription.active ? subscription.plan.toUpperCase() : "FREE"}</span>
          <strong>Upgrade</strong>
        </button>
        <button className="owner-button" onClick={openAdminPanel}>
          ⚙ Owner controls
        </button>
        <button className="install-button" onClick={() => { setMobileMenuOpen(false); installApp(); }}>
          ↓ Install RUDE AI
        </button>

        <div className="agent-list" aria-label="AI agents">
          {AGENTS.map((agent) => (
            <button
              className={`agent-card ${activeAgent === agent.id ? "active" : ""}`}
              key={agent.id}
              onClick={() => selectAgent(agent)}
            >
              <span className="agent-icon">{agent.icon}</span>
              <span>
                <strong>{agent.name}</strong>
                <small>{agent.role}</small>
              </span>
              {agent.plan !== "free" && <b>{agent.plan.toUpperCase()}</b>}
            </button>
          ))}
        </div>

        <button className="new-chat" onClick={startNewChat}>
          <span>＋</span> New chat
        </button>

        <div className="tool-menu" aria-label="AI tools">
          {TOOLS.map(([id, label]) => (
            <button
              className={`tool ${activeTool === id ? "active" : ""}`}
              key={id}
              onClick={() => selectTool(id)}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="history">
          <p className="history-label">Recent chats</p>
          {conversations.map((chat) => (
            <div
              className={`history-item ${conversationId === chat.id ? "selected" : ""}`}
              key={chat.id}
            >
              <button className="history-title" onClick={() => openConversation(chat.id)}>
                {chat.title}
              </button>
              <button
                className="delete-button"
                onClick={() => deleteConversation(chat.id)}
                aria-label={`Delete ${chat.title}`}
              >
                ×
              </button>
            </div>
          ))}
        </div>
      </aside>

      <section className="chat-panel">
        <header className="desktop-header">
          <div className="workspace-path">
            <span>Workspace</span>
            <span className="path-divider">/</span>
            <strong>{TOOLS.find(([id]) => id === activeTool)?.[1] || "Chat"}</strong>
          </div>
          <div className="assistant-status">
            <span className="status-dot" />
            <span>{AGENTS.find((agent) => agent.id === activeAgent)?.name || "Nova"}</span>
            <small>Ready to help</small>
          </div>
        </header>
        <header className="mobile-header">
          <div className="brand-lockup">
            <span className="brand-symbol">R</span>
            <span className="mobile-brand-name">RUDE AI</span>
          </div>
          <div className="mobile-header-actions">
            <button
              className="icon-button"
              onClick={() => setMobileMenuOpen(true)}
              aria-expanded={mobileMenuOpen}
              aria-label="Open navigation menu"
            >
              ☰
            </button>
            <button className="icon-button" onClick={startNewChat} aria-label="New chat">＋</button>
            <button className="icon-button" onClick={installApp} aria-label="Install RUDE AI">↓</button>
            <button
              className="icon-button"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
              aria-label="Toggle color theme"
            >
              {theme === "dark" ? "☀" : "☾"}
            </button>
          </div>
        </header>

        <div className="mobile-tools" aria-label="AI tools">
          {TOOLS.map(([id, label]) => (
            <button
              className={activeTool === id ? "active" : ""}
              key={id}
              onClick={() => selectTool(id)}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="messages">
          {messages.length === 0 && (
            <div className="empty-state">
              <div className="welcome-icon"><span>✦</span></div>
              <p className="welcome-kicker">YOUR AI WORKSPACE</p>
              <h2>What would you like to<br className="desktop-break" /> make today?</h2>
              <p className="welcome-copy">
                Ask anything, explore an idea, or get a little help getting started.
              </p>
              <div className="starter-prompts">
                {(STARTER_PROMPTS[activeTool] || STARTER_PROMPTS.chat).map((prompt) => (
                  <button key={prompt} onClick={() => choosePrompt(prompt)}>
                    <span>↗</span>{prompt}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((message, index) => (
            <article
              className={`message ${message.role}`}
              key={`${message.role}-${index}`}
            >
              <div className="avatar">{message.role === "user" ? "You" : "AI"}</div>
              <div className="message-content">{message.content}</div>
            </article>
          ))}

          {loading && (
            <article className="message assistant">
              <div className="avatar">AI</div>
              <div className="typing"><span /><span /><span /></div>
            </article>
          )}
          <div ref={bottomRef} />
        </div>

        {error && <div className="error-banner">{error}</div>}

        <form className="composer" onSubmit={sendMessage}>
          <label className="language-control">
            <span>Reply in</span>
            <input
            className="language-select"
            list="rude-ai-languages"
            value={responseLanguage}
            onChange={(event) => setResponseLanguage(event.target.value)}
            aria-label="Answer language"
            placeholder="Auto-detect"
            maxLength={60}
            />
          </label>
          <datalist id="rude-ai-languages">
            {[
              "auto", "English", "Hindi", "Hinglish", "Bengali", "Tamil",
              "Telugu", "Marathi", "Urdu", "Gujarati", "Punjabi", "Kannada",
              "Malayalam", "Spanish", "French", "German", "Arabic", "Chinese",
              "Japanese", "Korean", "Portuguese", "Russian", "Indonesian",
              "Turkish", "Swahili",
            ].map((language) => <option value={language} key={language} />)}
          </datalist>
          {attachment && (
            <div className="attachment-chip">
              <span>{attachment.name}</span>
              <button type="button" onClick={() => setAttachment(null)}>×</button>
            </div>
          )}
          <label className="attach-button" aria-label="Upload image or PDF">
            ＋
            <input
              type="file"
              accept="image/*,.pdf,application/pdf"
              onChange={(event) => setAttachment(event.target.files?.[0] || null)}
              hidden
            />
          </label>
          <button
            type="button"
            className={`voice-button ${listening ? "listening" : ""}`}
            onClick={startVoiceInput}
            aria-label="Voice input"
          >
            ◎
          </button>
          <button
            type="button"
            className="speak-button"
            onClick={speakLatestAnswer}
            aria-label="Read latest answer aloud"
          >
            ♪
          </button>
          <textarea
            ref={inputRef}
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) sendMessage(event);
            }}
            placeholder="Message AI..."
            rows="1"
          />
          <button type="submit" disabled={!input.trim() || loading} aria-label="Send message">
            ↑
          </button>
        </form>
        <p className="disclaimer">AI answers can be wrong. Please verify important information.</p>
      </section>
      {showPlans && (
        <div className="plan-overlay" role="dialog" aria-modal="true" aria-label="RUDE AI plans">
          <div className="plan-modal">
            <button className="plan-close" onClick={() => setShowPlans(false)}>×</button>
            <p className="eyebrow">RUDE AI Membership</p>
            <h2>Choose your power</h2>
            <div className="billing-toggle">
              <button
                className={billingCycle === "monthly" ? "active" : ""}
                onClick={() => setBillingCycle("monthly")}
              >
                Monthly
              </button>
              <button
                className={billingCycle === "yearly" ? "active" : ""}
                onClick={() => setBillingCycle("yearly")}
              >
                Yearly
              </button>
            </div>
            <div className="plan-grid">
              {plans.map((plan) => (
                <article className={`plan-card ${plan.id === "ultra" ? "featured" : ""}`} key={plan.id}>
                  {plan.id === "ultra" && <span className="popular">BEST VALUE</span>}
                  <h3>{plan.name}</h3>
                  <p className="price">
                    ₹{billingCycle === "monthly" ? plan.monthly : plan.yearly}
                    <small>/{billingCycle === "monthly" ? "month" : "year"}</small>
                  </p>
                  <ul>
                    {plan.agents.map((agentId) => (
                      <li key={agentId}>
                        {AGENTS.find((agent) => agent.id === agentId)?.name || agentId}
                      </li>
                    ))}
                  </ul>
                  {plan.id === "free" ? (
                    <button disabled>Free agent</button>
                  ) : (
                    <button disabled>Payments not connected</button>
                  )}
                </article>
              ))}
            </div>
            <p className="payment-note">
              Pricing is displayed for planning. Premium turns on only after a verified payment provider confirms payment.
            </p>
          </div>
        </div>
      )}
      {showAdmin && (
        <div className="plan-overlay" role="dialog" aria-modal="true" aria-label="Owner controls">
          <section className="admin-modal">
            <button className="plan-close" onClick={() => setShowAdmin(false)}>×</button>
            <p className="eyebrow">Private owner area</p>
            <h2>RUDE AI controls</h2>
            {!isAdmin ? (
              <form className="admin-login" onSubmit={loginAdmin}>
                <label htmlFor="admin-password">Owner password</label>
                <input
                  id="admin-password"
                  type="password"
                  autoComplete="current-password"
                  maxLength={128}
                  required
                  value={adminPassword}
                  onChange={(event) => setAdminPassword(event.target.value)}
                />
                <button type="submit">Unlock owner controls</button>
                <p className="payment-note">
                  Password ko locally hash karke private `.env` mein set karein. Raw password ya hash frontend code/chat mein mat likhein.
                </p>
              </form>
            ) : (
              <form className="admin-settings" onSubmit={saveAdminSettings}>
                <label htmlFor="model-name">Gemini model</label>
                <input
                  id="model-name"
                  value={adminSettings.model}
                  pattern="gemini-[A-Za-z0-9._-]{1,80}"
                  maxLength={86}
                  required
                  onChange={(event) =>
                    setAdminSettings({ ...adminSettings, model: event.target.value })
                  }
                />
                <label htmlFor="response-language">Default answer language</label>
                <input
                  id="response-language"
                  value={adminSettings.response_language}
                  maxLength={60}
                  required
                  placeholder="auto, Hindi, Bengali, Tamil..."
                  onChange={(event) =>
                    setAdminSettings({
                      ...adminSettings,
                      response_language: event.target.value,
                    })
                  }
                />
                <label htmlFor="owner-instructions">Shared AI instructions</label>
                <textarea
                  id="owner-instructions"
                  value={adminSettings.common_instructions}
                  maxLength={2000}
                  rows={5}
                  onChange={(event) =>
                    setAdminSettings({
                      ...adminSettings,
                      common_instructions: event.target.value,
                    })
                  }
                />
                <div className="instruction-group">
                  <h3>Agent instructions</h3>
                  {Object.entries(adminSettings.agent_instructions || {}).map(
                    ([agentId, instructions]) => (
                      <label className="instruction-field" key={agentId}>
                        {AGENTS.find((agent) => agent.id === agentId)?.name || agentId}
                        <textarea
                          value={instructions}
                          maxLength={2000}
                          rows={3}
                          onChange={(event) =>
                            setAdminSettings({
                              ...adminSettings,
                              agent_instructions: {
                                ...adminSettings.agent_instructions,
                                [agentId]: event.target.value,
                              },
                            })
                          }
                        />
                      </label>
                    ),
                  )}
                </div>
                <div className="instruction-group">
                  <h3>Tool instructions</h3>
                  {Object.entries(adminSettings.tool_instructions || {}).map(
                    ([toolId, instructions]) => (
                      <label className="instruction-field" key={toolId}>
                        {toolId[0].toUpperCase() + toolId.slice(1)}
                        <textarea
                          value={instructions}
                          maxLength={2000}
                          rows={3}
                          onChange={(event) =>
                            setAdminSettings({
                              ...adminSettings,
                              tool_instructions: {
                                ...adminSettings.tool_instructions,
                                [toolId]: event.target.value,
                              },
                            })
                          }
                        />
                      </label>
                    ),
                  )}
                </div>
                <p className="payment-note">
                  API keys stay server-only in `.env`. Model, language and instruction changes take effect on your next message.
                </p>
                {adminSaved && <p className="admin-saved">Settings saved.</p>}
                <div className="admin-actions">
                  <button type="submit">Save settings</button>
                  <button type="button" className="secondary" onClick={logoutAdmin}>
                    Lock owner area
                  </button>
                </div>
              </form>
            )}
            {adminError && <p className="admin-error">{adminError}</p>}
          </section>
        </div>
      )}
      {showInstallHelp && (
        <div className="plan-overlay" role="dialog" aria-modal="true" aria-label="Install RUDE AI">
          <section className="admin-modal install-modal">
            <button className="plan-close" onClick={() => setShowInstallHelp(false)}>×</button>
            <p className="eyebrow">Use on every device</p>
            <h2>Install RUDE AI</h2>
            <p>Android/Chrome: browser menu → “Install app” or “Add to Home screen”.</p>
            <p>iPhone/iPad Safari: Share → “Add to Home Screen”.</p>
            <p>Computer: use the install icon in the browser address bar or its menu.</p>
            <p className="payment-note">
              Install from an HTTPS website. To share owner settings between devices, host the app and API securely at the same trusted domain.
            </p>
          </section>
        </div>
      )}
      </main>
    </>
  );
}
