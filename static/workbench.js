"use strict";

const icons = {
    brand: '<rect x="4" y="5" width="16" height="6" rx="1.5"/><rect x="4" y="13" width="16" height="6" rx="1.5"/><path d="M8 8h.01M8 16h.01M12 8h4M12 16h4"/>',
    home: '<rect x="3.5" y="3.5" width="7" height="7" rx="1.2"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.2"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.2"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.2"/>',
    quote: '<path d="m12 3 8 4.5v9L12 21l-8-4.5v-9L12 3ZM4.5 7.8 12 12l7.5-4.2M12 12v9M8 5.3l8 4.6"/>',
    tender: '<path d="M13 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V10ZM13 3v7h7M8 13h8M8 17h8"/>',
    policy: '<path d="M4 4h6a3 3 0 0 1 2 1 3 3 0 0 1 2-1h6v15h-6a4 4 0 0 0-2 1 4 4 0 0 0-2-1H4ZM12 5v15M7 8h2M7 12h2M15 8h2M15 12h2"/>',
    resources: '<path d="M4 6.5h16v13H4zM3 4h18v3H3zM9 11h6"/>',
    inbox: '<path d="M3 13 6.5 5h11l3.5 8v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 13h5l2 2h4l2-2h5"/>',
    chevron: '<path d="m9 6 6 6-6 6"/>',
    message: '<path d="M6 5h12a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H9l-5 3V7a2 2 0 0 1 2-2Z"/><path d="M8 9h8m-8 4h5"/>',
    arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
    back: '<path d="M20 12H5m6-6-6 6 6 6"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    close: '<path d="m6 6 12 12M18 6 6 18"/>',
    clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3 2"/>',
    alert: '<path d="M10.3 4a2 2 0 0 1 3.4 0l6.9 12a2 2 0 0 1-1.7 3H5.1a2 2 0 0 1-1.7-3ZM12 9v4m0 3h.01"/>',
    check: '<circle cx="12" cy="12" r="8.5"/><path d="m8 12 2.5 2.5L16 9"/>',
    download: '<path d="M12 3v12m-4-4 4 4 4-4M5 15v5h14v-5"/>',
    sparkle: '<path d="M12 3l2.2 6.8L21 12l-6.8 2.2L12 21l-2.2-6.8L3 12l6.8-2.2ZM19 3v4m-2-2h4"/>',
};

const workflows = {
    quote: {title: "配置报价", action: "新建报价", detail: "选型、测算供货与逐设备授权", tone: ""},
    tender: {title: "招投标", action: "新建投标审查", detail: "核对条款、归档标书与用印", tone: "violet"},
    policy: {title: "政策中心", action: "发起政策发布", detail: "查询适用条款、审阅版本与发布", tone: "mint"},
};
const navLabels = {chat: "AI 对话", overview: "工作总览", ...Object.fromEntries(Object.entries(workflows).map(([key, item]) => [key, item.title])), resources: "资料库", inbox: "我的待办"};
const assistantProviders = {codex: "Codex", workbuddy: "WorkBuddy"};
const states = {
    running: "计算中", blocked: "待修订", pending: "待审批", approved: "已完成", rejected: "已退回",
    archive_ready: "待归档", archived: "待用印", precheck: "预审完成", cancelled: "已取消", passed: "通过",
};
const stageLabels = {
    submitted: "提交", requirement: "需求确认", configuration: "配置核对", pricing: "逐行定价",
    contract: "条款审查", audit: "条款审查", strategy: "对标策略", response: "应答材料",
    diff: "版本差异", audience: "通知名单", decision: "流程决策", verdict: "流程决策",
    waiting: "人工审批", archived: "标书归档", seal_requested: "发起用印", signed: "审批决定", completed: "结果登记", codex: "Codex 分析",
};
const main = document.querySelector("#main");
const sidebar = document.querySelector("#sidebar");
const topbar = document.querySelector("#topbar");
const editor = document.querySelector("#editor");
const taskDialog = document.querySelector("#task-dialog");
const assistantPanel = document.querySelector("#assistant-panel");
const policyAuth = document.querySelector("#policy-auth");
const numberFormat = new Intl.NumberFormat("zh-CN", {maximumFractionDigits: 2});
const dateFormat = new Intl.DateTimeFormat("zh-CN", {timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23"});
const currency = value => value == null || value === "" ? "—" : `¥${numberFormat.format(value)}`;
const safe = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[ch]);
const icon = name => `<svg viewBox="0 0 24 24" aria-hidden="true">${icons[name] || icons.tender}</svg>`;
const iconBox = (name, tone = "") => `<span class="icon-box ${tone}">${icon(name)}</span>`;
const timestamp = value => value && !Number.isNaN(Date.parse(value)) ? dateFormat.format(new Date(value)) : "—";
const status = (value, label) => `<span class="status ${safe(value)}">${safe(label || states[value] || value || "—")}</span>`;
const projectName = value => app.data?.projects?.[value] || (value && value !== "*" ? value : "全局");
const roleName = value => app.data?.roles?.[value] || value || "—";
const routeLink = (page, id) => `#${page}${id ? `/${encodeURIComponent(id)}` : ""}`;
const currentHash = () => {
    const [page, id, draft] = window.location.hash.slice(1).split("/");
    return {page: Object.hasOwn(navLabels, page) ? page : "chat",
        id: Object.hasOwn(workflows, page) && /^\d+$/.test(id || "") ? Number(id) : null,
        draftId: page === "quote" && id === "draft" && pathId(draft) ? draft : null,
        sourceId: page === "policy" && id === "source" && pathId(draft) ? draft : null,
        chatId: page === "chat" && pathId(id) ? id : null};
};
const pathId = value => Boolean(value && /^[A-Za-z0-9_-]+$/.test(value));
const app = {data: null, inbox: null, route: currentHash(), detail: null, tab: "result", resource: "catalog", filters: {}, selectedTask: null, toastTimer: null, assistantProvider: "codex"};
const chat = {list: [], sessions: new Map(), error: "", creating: false};
const policy = {project: "", query: "", source: null, revision: 0};

async function request(path, data) {
    const options = data === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)};
    const response = await fetch(path, options);
    const result = await response.json().catch(() => null);
    if (!response.ok) throw new Error(result?.error || `请求失败（${response.status}）`);
    return result;
}

function toast(message, error = false) {
    const target = document.querySelector("#toast");
    window.clearTimeout(app.toastTimer);
    target.textContent = message;
    target.className = `toast show${error ? " error" : ""}`;
    app.toastTimer = window.setTimeout(() => { target.className = "toast"; }, 4500);
}

function panel(title, content, action = "") {
    return `<section class="panel"><header class="panel-header"><div class="section-heading"><h2>${title}</h2>${action}</div></header><div class="panel-body">${content}</div></section>`;
}

function sectionHeading(title, action = "") {
    return `<div class="section-heading"><h2>${title}</h2>${action}</div>`;
}

function heading(title, desc, actions = "") {
    return `<div class="page-heading"><div><h1>${safe(title)}</h1>${desc ? `<p>${safe(desc)}</p>` : ""}</div><div class="actions">${actions}</div></div>`;
}

function empty(title, message = "", action = "", glyph = "inbox") {
    return `<div class="empty"><div>${iconBox(glyph)}<h3>${safe(title)}</h3>${message ? `<p>${safe(message)}</p>` : ""}${action}</div></div>`;
}

function button(text, action, style = "secondary", glyph = "", attrs = "") {
    return `<button type="button" class="button ${style}" data-action="${action}" ${attrs}>${glyph ? icon(glyph) : ""}${text}</button>`;
}

function link(text, href, style = "secondary", glyph = "") {
    return `<a class="button ${style}" href="${safe(href)}">${glyph ? icon(glyph) : ""}${text}</a>`;
}

function table(labels, rows, label) {
    return `<div class="table-wrap" tabindex="0" role="region" aria-label="${safe(label)}"><table><thead><tr>${labels.map(name => `<th scope="col">${name}</th>`).join("")}</tr></thead><tbody>${rows.map(row => `<tr>${row.map(cell => `<td>${cell}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function caseLink(item) {
    return `<a class="strong-link" href="${routeLink(item.kind, item.id)}">${safe(item.title)}</a><div class="muted">${safe(item.code || "")}</div>`;
}

function canCreate(kind) {
    return app.data?.role === (kind === "policy" ? "policy_director" : "sales");
}

function createButton(kind, style = "primary") {
    return canCreate(kind) ? button(workflows[kind].action, "new-case", style, "plus", `data-kind="${kind}"`) : "";
}

function renderShell() {
    const page = app.route.page;
    const pending = (app.inbox?.tasks || app.inbox?.pending_tasks || []).length;
    const unread = (app.inbox?.notifications || []).filter(notice => !notice.read_at).length;
    const navigation = key => `<a href="${routeLink(key)}" ${page === key ? 'aria-current="page"' : ""}>${icon({chat: "sparkle", overview: "home"}[key] || key)}<span>${navLabels[key]}</span>${key === "inbox" && pending + unread > 0 ? `<span class="nav-count" aria-label="${pending + unread} 条待处理">${pending + unread}</span>` : ""}</a>`;
    const history = page === "chat" && app.data ? `<section class="chat-sidebar"><header><h2>历史记录</h2>${button("新建对话", "new-chat", "secondary", "plus", chat.creating ? "disabled" : "")}</header><nav id="chat-history" aria-label="历史记录"></nav></section>` : "";
    sidebar.innerHTML = `<a class="brand" href="#chat"><span class="brand-mark">${icon("brand")}</span><strong class="brand-name">硬件销售工作台</strong></a><nav class="nav">${navigation("chat")}<div class="nav-label">业务工作台</div>${navigation("overview")}${Object.keys(workflows).map(navigation).join("")}${navigation("inbox")}${navigation("resources")}</nav>${history}<div class="sidebar-footer"><span>本地演示 · 合成数据</span></div>`;
    sidebar.classList.toggle("sidebar-chat", page === "chat");
    if (history) renderChatHistory();
    const selected = selectedMember();
    topbar.innerHTML = `<div class="crumb">${icon("home")}<span class="crumb-root">工作台</span><span class="crumb-separator">/</span><strong>${navLabels[page]}</strong></div><label class="identity"><span class="avatar" aria-hidden="true">${safe((selected?.name || roleName(app.data?.role)).slice(0, 1))}</span><span class="sr-only">切换演示身份</span><select id="identity"${app.data ? "" : " disabled"}>${(app.data?.members || []).map(member => `<option value="${safe(member.id)}" data-role="${safe(member.role)}" ${selected?.id === member.id ? "selected" : ""}>${safe(`${member.name} · ${roleName(member.role)}${member.project ? ` · ${projectName(member.project)}` : ""}`)}</option>`).join("")}</select></label>`;
    if (page !== "chat" && (page !== "policy" || app.route.id) && app.data) topbar.insertAdjacentHTML("beforeend", assistantButton());
}

function selectedMember() {
    return app.data?.member || app.inbox?.member || app.data?.members?.find(member => member.id === app.data.member_id) || app.data?.members?.find(member => member.role === app.data.role);
}

const assistantSessions = new Map();
const assistantPrompts = {
    chat: [["生成配置方案", "东区政企项目需要通算服务器 4 台、AI 推理服务器 2 台，预算 50 万元，24 天内交付。请生成配置方案。", "quote", "按预算、数量与交期选型"], ["查看工作待办", "我有哪些待处理事项？请给我可打开的入口。", "inbox", "查找需要处理的事项"], ["查找适用政策", "在哪里查看当前生效的销售政策？", "policy", "定位政策中心与适用版本"]],
    quote: [["梳理报价", "请梳理当前报价的进度、限制和下一步。", "quote"]],
    tender: [["梳理投标进度", "请梳理当前投标事项及下一步。", "tender"]],
    policy: [["查询有效政策", "请帮我查找当前适用的有效政策及其版本。", "policy"]],
    overview: [["查看工作重点", "请帮我梳理当前工作中优先处理的事项。", "home"]],
    resources: [["查找资料", "这里有哪些可用的设备资料和业务模板？", "resources"]],
    inbox: [["梳理待办", "当前有哪些待处理事项？请给出可打开的入口。", "inbox"]],
};

function assistantButton() {
    return button("AI 助手", "open-assistant", "secondary assistant-toggle", "sparkle", 'aria-haspopup="dialog" aria-controls="assistant-panel"');
}

function assistantContext(origin) {
    const form = origin?.closest("dialog")?.querySelector("#case-form");
    const kind = form?.dataset.kind;
    const {page, id} = kind ? {page: kind, id: Number(form.dataset.caseId) || null} : app.route;
    const draftId = Number(form ? form.dataset.draftId : app.route.draftId);
    const project = draftId ? app.draft?.project : form?.elements.project?.value || (id ? app.detail?.project : page === "policy" ? policyProject() : null);
    return {page, ...(id ? {case_id: id} : {}), ...(draftId ? {draft_id: draftId} : {}), ...(project ? {project} : {})};
}

function assistantSession(context) {
    const key = JSON.stringify([selectedMember()?.id || app.data?.role, context.page, context.case_id, context.project, context.draft_id]);
    if (!assistantSessions.has(key)) assistantSessions.set(key, {messages: [], draft: "", pending: false, error: ""});
    return assistantSessions.get(key);
}

function assistantLinks(links) {
    if (!Array.isArray(links)) return [];
    return links.filter(item => typeof item?.title === "string" && typeof item.href === "string"
        && item.href === item.href.trim()
        && /^#(?:(?:chat|overview|resources|inbox)|(?:quote|tender|policy)(?:\/[1-9]\d*)?|quote\/draft\/[A-Za-z0-9_-]+|policy\/source\/[A-Za-z0-9_-]+)$/.test(item.href));
}

function chatState(data = {}) {
    return {messages: [], draft: "", pending: false, error: "", ...data};
}

function renderChatHistory() {
    const history = sidebar.querySelector("#chat-history");
    if (!history) return;
    history.innerHTML = chat.error
        ? `<p role="alert">${safe(chat.error)}</p>${button("重试", "reload")}`
        : chat.list.map(item => `<a href="${routeLink("chat", item.id)}" ${String(item.id) === app.route.chatId ? 'aria-current="page"' : ""}>${icon("message")}<span class="history-entry"><span>${safe(item.title || "新建对话")}</span><small>${timestamp(item.updated_at)}</small></span></a>`).join("")
            || '<p class="muted">暂无对话</p>';
}

async function loadChatHistory() {
    const member = selectedMember()?.id;
    try {
        const result = await request("/api/conversations");
        if (member !== selectedMember()?.id) return;
        chat.list = result.conversations || [];
        chat.error = "";
    } catch (error) {
        if (member !== selectedMember()?.id) return;
        chat.error = error.message;
    }
    renderChatHistory();
}

async function createConversation(state) {
    const member = selectedMember()?.id;
    const result = await request("/api/conversations", {});
    if (member !== selectedMember()?.id) return null;
    const id = String(result.id);
    state.id = id;
    chat.sessions.set(id, state);
    return id;
}

function activateChat(id) {
    window.history.replaceState(null, "", routeLink("chat", id));
    app.route.chatId = id;
    chat.blank = null;
    renderChatHistory();
}

function renderAssistant(target, context, drawer, conversation, inline = false) {
    const local = drawer || inline;
    const state = local ? assistantSession(context) : conversation;
    const label = inline ? "政策问答" : drawer ? "AI 助手" : "今天想配置什么？";
    const headingTag = local ? "h2" : "h1";
    const assistantTitle = inline ? "policy-assistant-title" : "assistant-title";
    const messageId = inline ? "policy-assistant-message" : "assistant-message";
    const current = [navLabels[context.page], context.case_id ? app.detail?.title || `事项 ${context.case_id}` : "", context.project ? projectName(context.project) : ""].filter(Boolean).join(" · ");
    const heading = `<header class="assistant-heading"><span class="assistant-mark">${icon("sparkle")}</span><div><${headingTag} id="${assistantTitle}">${label}</${headingTag}>
        <p>${inline ? "查询适用条款并打开引用的正式文件或邮件。" : drawer ? `当前页面　${safe(current)}` : "从客户需求出发，生成设备清单、报价与预计交期。"}</p></div>${drawer ? button(icon("close"), "close-assistant", "assistant-close", "", 'aria-label="关闭 AI 助手"') : ""}</header>`;
    const messages = `<div ${inline ? "" : 'id="assistant-thread"'} class="assistant-thread" role="log" aria-label="对话记录" aria-live="polite"></div>`;
    const prompts = `<div class="assistant-prompts">${assistantPrompts[context.page].map(([title, prompt, glyph, detail]) => local
        ? button(safe(title), "assistant-prompt", "secondary", glyph, `data-prompt="${safe(prompt)}"`)
        : `<button type="button" class="prompt-card" data-action="assistant-prompt" data-prompt="${safe(prompt)}">${iconBox(glyph)}<span><strong>${safe(title)}</strong><small>${safe(detail)}</small></span>${icon("chevron")}</button>`).join("")}</div>`;
    const send = `<button type="submit" class="button primary">${icon("arrow")}发送</button>`;
    target.innerHTML = `<section class="assistant ${inline ? "assistant-inline" : drawer ? "assistant-drawer" : "assistant-home"}">
        ${local ? heading + messages + prompts : `<div class="chat-content"><div class="chat-welcome">${heading}${prompts}</div>${messages}</div>`}
        <form id="${inline ? "policy-assistant-form" : "assistant-form"}" class="assistant-form"><label for="${messageId}" class="sr-only">向 AI 助手提问</label><div class="assistant-input"><textarea id="${messageId}" rows="2" maxlength="1000" placeholder="${local ? "输入你的问题…" : "描述客户需求，或输入你想了解的问题…"}" required>${safe(state.draft)}</textarea>${local ? send : ""}</div>
        <div class="assistant-selection"><label><span>AI 后端</span><select name="provider"><option value="codex">Codex</option><option value="workbuddy">WorkBuddy</option></select></label><p class="assistant-note" aria-live="polite"></p>${local ? "" : send}</div></form>
    </section>`;
    const form = target.querySelector(".assistant-form");
    const input = form.querySelector("textarea");
    const thread = target.querySelector(".assistant-thread");
    const scrollRegion = local ? thread : target.querySelector(".chat-content");
    const providerSelect = form.elements.provider;
    providerSelect.value = app.assistantProvider;
    const submitButton = form.querySelector("button");
    const providerNote = form.querySelector(".assistant-note");
    const update = () => {
        const providerName = assistantProviders[providerSelect.value];
        submitButton.disabled = providerSelect.disabled = state.pending;
        submitButton.setAttribute("aria-label", `发送给 ${providerName}`);
        providerNote.textContent = providerSelect.value === "codex" ? "使用本机 Codex CLI 的登录额度。"
            : app.data?.workbuddy?.status === "ready" ? "由已连接的 WorkBuddy PC 本地助理处理。" : "请按 README 配置 WorkBuddy 授权。";
        const hasActivity = state.messages.length > 0 || Boolean(state.error);
        target.querySelector(".assistant-prompts").hidden = hasActivity;
        if (!local) target.querySelector(".chat-welcome").hidden = hasActivity;
        thread.innerHTML = state.messages.map(({role, content, links, solution, engine}) => {
            const actions = assistantLinks(links).filter(item => item.href !== solution?.href);
            if (pathId(solution?.id)) actions.unshift({title: "查看配置方案", href: `#quote/draft/${solution.id}`});
            return `<article class="assistant-turn ${role === "user" ? "user" : "assistant"}">${!local && role === "assistant" ? `<span class="turn-mark">${icon("sparkle")}</span>` : ""}<div class="turn-content"><h3>${role === "user" ? "你" : assistantProviders[engine] || "AI 助手"}</h3><p>${safe(content)}</p>${actions.length ? `<div class="assistant-links">${actions.map(item => link(safe(item.title), item.href, "secondary", "arrow")).join("")}</div>` : ""}</div></article>`;
        }).join("")
            + (state.pending ? `<p class="assistant-status typing" role="status"><span class="typing-dots" aria-hidden="true"><i></i><i></i><i></i></span>${assistantProviders[state.pendingProvider] || providerName} 正在处理…</p>` : "")
            + (state.error ? `<div class="assistant-status" role="alert"><p>${safe(state.error)}</p><p>可重新发送，或通过${drawer ? "业务导航" : "侧边导航"}打开业务页面。</p></div>` : "");
        if (thread.textContent) scrollRegion.scrollTop = scrollRegion.scrollHeight;
    };
    state.update = update;
    providerSelect.addEventListener("change", () => {
        app.assistantProvider = providerSelect.value;
        update();
    });
    update();
    input.addEventListener("input", () => { state.draft = input.value; });
    input.addEventListener("keydown", event => {
        if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
        event.preventDefault();
        if (!state.pending) form.requestSubmit();
    });
    target.querySelectorAll('[data-action="assistant-prompt"]').forEach(control => control.addEventListener("click", () => {
        input.value = state.draft = control.dataset.prompt;
        input.focus();
    }));
    form.addEventListener("submit", async event => {
        event.preventDefault();
        const message = input.value.trim();
        if (!message || state.pending) return;
        const provider = providerSelect.value;
        const history = state.messages.slice(-6).map(({role, content}) => ({role, content}));
        state.messages.push({role: "user", content: message});
        input.value = state.draft = "";
        state.pending = true;
        state.pendingProvider = provider;
        state.error = "";
        update();
        try {
            const member = selectedMember()?.id;
            const route = app.route;
            const id = local ? null : state.id || await createConversation(state);
            if (member !== selectedMember()?.id) return;
            if (!local && app.route === route && route.page === "chat" && !route.chatId) activateChat(id);
            const response = await request("/api/assistant", {message, history, context, provider, ...(id ? {conversation_id: Number(id)} : {})});
            if (response?.status !== "ok" || response.engine !== provider || typeof response.text !== "string") {
                throw new Error(response?.text || "AI 助手暂时无法回答。");
            }
            state.messages.push({role: "assistant", content: response.text, links: response.links, solution: response.solution, engine: response.engine});
            if (!local && member === selectedMember()?.id) {
                void loadChatHistory();
                if (app.route === route && currentHash().chatId === String(id) && pathId(response.solution?.id)) {
                    window.location.hash = `#quote/draft/${response.solution.id}`;
                }
            }
        } catch (error) {
            state.messages.pop();
            state.error = error.message || "AI 助手暂时无法回答。";
            if (!state.draft) state.draft = message;
            const currentInput = state.form?.querySelector("textarea");
            if (currentInput && !currentInput.value) currentInput.value = state.draft;
        } finally {
            state.pending = false;
            state.update();
        }
    });
    state.form = form;
    if (drawer) thread.addEventListener("click", event => {
        const entry = event.target.closest("a");
        if (entry) {
            if (editor.open || taskDialog.open) {
                entry.target = "_blank";
                entry.rel = "noopener";
            }
            assistantPanel.close();
        }
    });
}

function caseTable(items, overview = false) {
    return table(["事项", ...(overview ? ["类型"] : []), "项目", "状态", "更新"], items.map(item => [
        caseLink(item), ...(overview ? [workflows[item.kind]?.title || ""] : []), safe(projectName(item.project)),
        status(item.status), `<span class="nowrap numeric">${timestamp(item.updated_at)}</span>`,
    ]), "业务事项");
}

function releaseList() {
    const releases = app.data.releases || [];
    if (!releases.length) return '<p class="muted">暂无有效政策记录。</p>';
    return releases.map(release => `<div class="policy-mini"><div><strong>${safe(projectName(release.scope))}</strong>${release.at ? `<div class="muted">${timestamp(release.at)} 生效</div>` : ""}</div><span class="version">v${safe(release.version)}</span></div>`).join("");
}

function renderOverview() {
    const counts = app.data.counts || {};
    const items = app.data.cases || [];
    const stats = [
        ["业务事项", counts.total ?? items.length, "tender", ""],
        ["待处理", (counts.pending || 0) + (counts.archive_ready || 0) + (counts.archived || 0), "clock", "amber"],
        ["待修订", counts.blocked || 0, "alert", "violet"],
        ["已完成", counts.approved || 0, "check", "mint"],
    ];
    return `${heading("工作总览", "在同一工作台核对配置、报价、标书与适用政策。", createButton("quote"))}
        <section aria-label="事项统计" class="stat-grid">${stats.map(([label, count, glyph, tone]) => `<div class="stat">${iconBox(glyph, tone)}<div class="stat-label">${label}</div><strong>${safe(count)}</strong></div>`).join("")}</section>
        <section>${sectionHeading("业务流程")}<div class="workflow-grid">${Object.entries(workflows).map(([kind, item]) => `<a class="workflow" href="#${kind}">${iconBox(kind, item.tone)}<div><h3>${item.title}</h3><p>${item.detail}</p></div>${icon("arrow")}</a>`).join("")}</div></section>
        <section class="split"><div>${sectionHeading("最近事项")}<div class="panel">${items.length ? caseTable(items.slice(0, 7), true) : empty("还没有业务事项", canCreate() ? "载入东区示例并提交第一份报价。" : "当前身份可查看授权范围内的业务事项。", canCreate() ? button("试用示例报价", "new-case", "secondary", "plus", 'data-kind="quote" data-preset="quote"') : "")}</div></div>
        <div>${sectionHeading("有效政策", '<a class="text-button" href="#policy">查看政策中心 →</a>')}<div class="panel"><div class="panel-body">${releaseList()}</div></div></div></section>`;
}

function scopeSelect(name, value, global = false, limit = true) {
    const member = selectedMember();
    const options = Object.entries(app.data.projects || {}).filter(([id]) => !limit || !member?.project || member.project === id);
    return `<select name="${name}" required>${global ? `<option value="*" ${value === "*" ? "selected" : ""}>全局</option>` : ""}${options.map(([id, label]) => `<option value="${safe(id)}" ${id === value ? "selected" : ""}>${safe(label)}</option>`).join("")}</select>`;
}

function workflowCases(kind) {
    const filter = app.filters[kind] || "all";
    const all = (app.data.cases || []).filter(item => item.kind === kind);
    const items = all.filter(item => filter === "all" || item.status === filter);
    const activeStates = [...new Set(all.map(item => item.status))];
    return `<div class="panel"><header class="panel-header"><div class="section-heading"><h2>${kind === "policy" ? "发布记录" : "事项列表"}</h2><label class="filters"><span class="sr-only">筛选状态</span><select data-filter="${kind}"><option value="all">全部状态</option>${activeStates.map(key => `<option value="${safe(key)}" ${filter === key ? "selected" : ""}>${safe(states[key] || key)}</option>`).join("")}</select></label></div></header>${items.length ? caseTable(items) : empty(all.length ? "没有符合条件的事项" : "暂无业务事项", all.length ? "可切换状态查看其他记录。" : canCreate(kind) ? "提交后在这里查看进度和佐证。" : "切换身份可查看其他授权范围。", !all.length && kind !== "policy" ? createButton(kind, "secondary") : "", kind)}</div>`;
}

function renderWorkflow(kind) {
    const examples = kind === "quote" ? [["23 天交付拦截", "quote"], ["24 天逐行签批", "quote-pass"]] : [["风险合同预审", "tender_risk"], ["可交付合同", "tender_ok"]];
    const sampleBox = canCreate() ? panel("示例输入", `<div class="stack">${examples.map(([label, preset]) => `<div>${button(label, "new-case", "secondary", "", `data-kind="${kind}" data-preset="${preset}"`)}</div>`).join("")}</div>`) : "";
    return `${heading(workflows[kind].title, workflows[kind].detail, createButton(kind))}<section class="${sampleBox ? "split" : ""}">${workflowCases(kind)}${sampleBox ? `<div>${sampleBox}</div>` : ""}</section>`;
}

function policyProject() {
    return policy.project || selectedMember()?.project || "*";
}

function sourceMeta(source) {
    return [source.kind === "email" ? "正式邮件" : "正式文件", source.sender || source.issuer, source.date, source.version && `版本 ${source.version}`, projectName(source.scope), source.status === "superseded" ? "已被替代" : "生效"]
        .filter(Boolean).map(safe).join(" · ");
}

function renderPolicySource(source) {
    return `<article class="policy-document"><h3>${safe(source.title)}</h3><p class="muted">${sourceMeta(source)}</p>
        ${source.sections?.length ? source.sections.map(section => `<section><h4>${safe(section.title)}</h4><p>${safe(section.text)}</p></section>`).join("") : `<p>${safe(source.text)}</p>`}</article>`;
}

function renderPolicy() {
    const project = policyProject();
    const {sourceId} = app.route;
    const sourceArea = sourceId
        ? panel("来源查阅", policy.source ? renderPolicySource(policy.source) : app.routeError ? `<p role="alert">${safe(app.routeError)}</p>` : '<p class="muted" role="status">正在读取来源…</p>', '<a class="text-button" href="#policy">返回政策查询</a>')
        : panel("生效政策与正式通知", `<form id="policy-search" class="policy-search">
            ${canCreate("policy") ? field("适用项目", scopeSelect("policy_project", project, true, false)) : `<div class="muted">适用范围　${safe(projectName(project))}</div>`}
            <div class="policy-search-row">${inputField("关键词", "q", policy.query, 'type="search" maxlength="200"')}<button class="button primary" type="submit">搜索</button></div>
        </form><div id="policy-results" aria-live="polite"></div>`);
    main.innerHTML = `${heading("政策中心", "", createButton("policy"))}
        <div class="policy-layout">${sourceArea}<div id="policy-assistant" class="panel panel-body" aria-labelledby="policy-assistant-title" role="region"></div></div>
        ${canCreate("policy") && !sourceId ? workflowCases("policy") : ""}`;
    renderAssistant(main.querySelector("#policy-assistant"), {page: "policy", project}, false, null, true);
    if (!sourceId) void loadPolicyResults();
}

async function loadPolicyResults() {
    const results = main.querySelector("#policy-results");
    if (!results) return;
    const revision = ++policy.revision;
    results.setAttribute("aria-busy", "true");
    results.innerHTML = '<p class="muted" role="status">正在查找政策资料…</p>';
    try {
        const params = new URLSearchParams({project: policyProject(), q: policy.query});
        const {sources} = await request(`/api/policy/sources?${params}`);
        if (!results.isConnected || policy.revision !== revision) return;
        const visible = sources.filter(source => pathId(source.id));
        results.innerHTML = visible.length ? `<p class="muted policy-count">共 ${visible.length} 条政策</p>${visible.map(source => `<article class="policy-source-row">
            <h3><a class="strong-link" href="#policy/source/${source.id}">${safe(source.title)}</a></h3>
            <p class="muted">${sourceMeta(source)}</p>${source.snippet ? `<p>${safe(source.snippet)}</p>` : ""}</article>`).join("")}`
            : '<p class="muted">未找到适用的政策资料。</p>';
    } catch (error) {
        if (results.isConnected && policy.revision === revision) results.innerHTML = `<p class="error-text" role="alert">${safe(error.message)}</p>`;
    } finally {
        if (policy.revision === revision) results.removeAttribute("aria-busy");
    }
}

function renderInbox() {
    const tasks = app.inbox?.tasks || app.inbox?.pending_tasks || [];
    const notices = app.inbox?.notifications || [];
    const pending = tasks.filter(task => !task.status || task.status === "pending");
    const rows = pending.map(task => {
        const item = task.case || app.data.cases?.find(item => item.id === task.case_id) || {};
        const kind = item.kind || task.kind || "quote";
        const id = item.id || task.case_id;
        return [`<a class="strong-link" href="${routeLink(kind, id)}">${safe(task.label || item.title || "审批任务")}</a><div class="muted">${safe(item.title || task.title || "")}</div>`, safe(projectName(item.project || task.project)), safe(roleName(task.role)), status("pending")];
    });
    const noticeHtml = notices.map(notice => `<details class="entry" data-notice="${safe(notice.case_id)}"><summary>${notice.read_at ? "" : '<span class="local-dot" aria-label="未读"></span>'}${safe(notice.title)} <span class="version">v${safe(notice.version)}</span> <span class="muted">${timestamp(notice.at)}</span></summary><p class="pre-wrap">${safe(notice.body)}</p>${/^#policy\/source\/[A-Za-z0-9_-]+$/.test(notice.source_href) ? link("查看正式文件", notice.source_href) : ""}</details>`).join("");
    return `${heading("我的待办", `${selectedMember()?.name || roleName(app.data.role)}的审批任务与站内通知`)}<section><div class="panel"><header class="panel-header"><h2>审批任务 <span class="muted">${pending.length} 项</span></h2></header>${rows.length ? table(["任务", "项目", "审批角色", "状态"], rows, "待办任务") : empty("当前没有待审批任务", "审批任务会按身份分配到这里。")}</div><div class="panel"><header class="panel-header"><h2>站内通知 <span class="muted" id="inbox-unread">${notices.filter(notice => !notice.read_at).length} 条未读</span></h2></header>${noticeHtml || empty("当前没有站内通知")}</div></section>`;
}

function renderResources() {
    const data = app.data.resources || {};
    const tabs = {catalog: "产品及部件", certificates: "证明样件", competitors: "友商资料"};
    const current = app.resource;
    const rows = data[current] || [];
    const catalogRows = rows.map(item => [
        `<details><summary class="strong-link">${safe(item.name)}</summary><div class="muted">${safe(item.spec || "")}</div>${item.bom?.length ? `<div class="muted">包含 ${item.bom.map(part => `${safe(part.code)} × ${safe(part.quantity)}`).join("、")}</div>` : ""}</details><div class="muted">${safe(item.code)}</div>`,
        safe(item.category), `<span class="nowrap">${currency(item.list_price)}</span>`, safe(item.stock), `${safe(item.lead_days)} 天`,
    ]);
    const filters = current === "catalog" ? `<div class="panel-header"><label class="filters"><span class="sr-only">搜索产品与部件</span><input type="search" id="catalog-search" placeholder="搜索型号、名称或品类" autocomplete="off"></label></div>` : "";
    const cards = current === "certificates" ? rows.map(item => `<div class="rule"><h3>${safe(item.name)}</h3><p>${safe(item.code)}</p><p class="muted">有效至 ${safe(item.expires)}</p></div>`).join("") : rows.map(item => `<div class="rule"><h3>${safe(item.name)}</h3><p class="muted">${safe(item.profile)}</p><p>${safe(item.strategy)}</p></div>`).join("");
    return `${heading("资料库", "查阅典配、可用库存与投标证明样件。")}<div class="subnav" aria-label="资料分类">${Object.entries(tabs).map(([key, label]) => button(label, "resource-tab", "", "", `data-tab="${key}" aria-pressed="${key === current}"`)).join("")}</div><section class="panel">${filters}${current === "catalog" ? `<div id="catalog-rows">${catalogRows.length ? table(["产品 / 编码", "品类", "目录单价", "可用量", "批次周期"], catalogRows, "产品目录") : empty("暂无产品记录")}</div>` : `<div class="panel-body rule-grid">${cards || empty("暂无资料")}</div>`}</section>`;
}

function payload(item, ...stages) {
    return item.events?.find(event => stages.includes(event.stage))?.payload || {};
}

function blockers(item) {
    const decision = payload(item, "decision", "verdict");
    if (!decision.blockers?.length) return "";
    return `<div class="strip alert"><strong>待处理问题</strong><ul>${decision.blockers.map(problem => `<li>${safe(typeof problem === "string" ? problem : problem.message || problem.summary || problem.label)}</li>`).join("")}</ul></div>`;
}

function caseActions(item) {
    const actions = [];
    if (item.kind === "tender" && item.status === "archive_ready" && canCreate()) actions.push(button("归档并发起用印", "archive", "primary", "resources"));
    if (item.archive || (item.kind === "quote" && item.status === "approved")) actions.push(link(item.kind === "tender" ? "下载归档包" : "下载报价单", `/api/cases/${item.id}/download`, "secondary", "download"));
    if (["blocked", "rejected", "precheck"].includes(item.status) && canCreate(item.kind)) actions.push(button("复制后重提", "revise", "primary", "plus"));
    if (item.kind === "quote" && item.status === "approved" && canCreate()) actions.push(button("用于投标", "new-tender", "primary", "plus"));
    if (item.tasks?.some(task => task.can_decide) && app.tab !== "approvals") actions.push(button("处理审批", "case-tab", "primary", "check", 'data-tab="approvals"'));
    return actions.join("");
}

function quoteLines(plan, pricing) {
    return plan.lines || pricing.lines || [];
}

function quoteResult(item) {
    const plan = payload(item, "configuration", "plan");
    const pricing = payload(item, "pricing", "price");
    const decision = payload(item, "decision", "verdict");
    const lines = quoteLines(plan, pricing);
    const pricingLines = pricing.lines || [];
    const linePrice = line => pricingLines.find(row => (row.id || row.line_id) === (line.id || line.line_id) && (row.id || row.line_id)) || pricingLines.find(row => row.code === line.code && row.unit_price === line.unit_price) || line;
    const metrics = `<div class="case-metrics"><div><span class="muted">含税拟报价</span><strong>${currency(plan.total ?? pricing.total)}</strong></div><div><span class="muted">客户预算</span><strong>${currency(item.input?.budget)}</strong></div><div><span class="muted">预计交付</span><strong>${plan.lead_days == null ? "—" : `${safe(plan.lead_days)} 天`}</strong></div></div>`;
    const dataRows = lines.map(line => {
        const price = linePrice(line);
        const rate = price.deviation_pct ?? line.deviation_pct ?? price.rate ?? price.adjustment ?? line.rate ?? pricing.rate;
        const deviation = Number.isFinite(rate) ? `${rate > 0 ? "+" : ""}${numberFormat.format(rate)}%` : "—";
        const reference = line.history?.[0]?.price ?? (typeof line.reference === "object" ? line.reference?.price : line.reference);
        const cohortPrice = ("average_price" in price || "average_price" in line)
            ? price.average_price == null && line.average_price == null ? "无同群成交样本" : `${currency(price.average_price ?? line.average_price)}<div class="muted">${safe(price.average_sample_count ?? line.average_sample_count)} 条同群成交</div>`
            : reference == null ? "—" : `${currency(reference)}<div class="muted">历史参考价${line.history?.[0]?.at ? ` · ${safe(line.history[0].at)}` : ""}</div>`;
        return [
            `<strong>${safe(line.name || line.code)}</strong><div class="muted">${safe(line.code)}${line.reason ? ` · ${safe(line.reason)}` : ""}</div>`,
            safe(line.quantity), `<span class="nowrap">${currency(line.list_price)}</span>`,
            `<span class="nowrap">${currency(price.unit_price ?? line.unit_price)}</span><div class="muted">${safe(deviation)}</div>`,
            `<span class="nowrap">${currency(price.total ?? line.total ?? line.line_total)}</span>`,
            cohortPrice,
            `${safe(roleName(price.role || line.approval_role || pricing.role))}${price.approval_reason ? `<div class="muted">${safe(price.approval_reason)}</div>` : ""}`,
        ];
    });
    const lineTable = lines.length ? `<section class="panel"><header class="panel-header">${sectionHeading("逐设备报价", pricing.version ? `<span class="version">政策 v${safe(pricing.version)}</span>` : "")}</header>${table(["设备 / SKU", "数量", "目录单价", "拟售单价", "行金额", "客群价格依据", "审批角色"], dataRows, "逐设备报价")}</section>` : "";
    const shortages = (plan.supply || []).filter(part => part.shortage);
    const supply = (plan.supply || []).length ? panel("供货测算", `${shortages.length ? `<p class="strip">${shortages.map(part => `${safe(part.name || part.code)} 缺 ${safe(part.shortage)} 件${part.days == null ? "，需确认供给来源" : `，补齐需 ${safe(part.days)} 天`}`).join("。")}</p>` : ""}${plan.component_days != null && plan.assembly_days != null ? `<p class="muted">物料齐套 ${safe(plan.component_days)} 天 · 装配 ${safe(plan.assembly_days)} 天 · 物流 ${safe(plan.logistics_days)} 天</p>` : ""}${table(["物料", "生产领料", "可用量", "缺口", "补齐天数"], plan.supply.map(part => [`${safe(part.name || part.code)}<div class="muted">${safe(part.code)}</div>`, safe(part.needed), safe(part.stock), safe(part.shortage), safe(part.days ?? "待核实")]), "供货明细")}`) : "";
    const technical = lines.some(line => line.bom?.length) || plan.alternatives?.length ? panel("配置明细", `${lines.filter(line => line.bom?.length).map(line => `<details class="details"><summary>${safe(line.code)} 单机 BOM</summary>${line.spec ? `<p class="muted">${safe(line.spec)}</p>` : ""}${table(["部件编码", "单机用量", "本行用量"], line.bom.map(part => [safe(part.code), safe(part.quantity), safe(part.quantity * line.quantity)]), `${line.code} BOM`)}</details>`).join("")}${plan.alternatives?.length ? `<details class="details"><summary>备选配置</summary>${table(["设备", "拟报价", "交付周期", "测算结果"], plan.alternatives.map(option => [safe(option.codes?.join("、")), currency(option.total), `${safe(option.days)} 天`, status(option.pass ? "passed" : "blocked", option.pass ? "可行" : "需调整")]), "备选配置")}</details>` : ""}`) : "";
    const summary = decision.brief ? panel("审批摘要", `<p>${safe(decision.brief)}</p>${pricing.source ? `<p class="muted">${safe(pricing.source)}</p>` : ""}`) : "";
    return `<div class="detail-stack">${blockers(item)}${metrics}${lineTable}${supply}${technical}${summary}</div>`;
}

function tenderResult(item) {
    const review = payload(item, "contract", "audit");
    const docs = payload(item, "response");
    const strategy = payload(item, "strategy");
    const plan = payload(item, "configuration", "plan");
    const decision = payload(item, "decision", "verdict");
    const checks = review.checks || [];
    const materials = docs.certificates || [];
    const archive = item.archive;
    const packageInfo = archive ? panel("归档与用印", `<div class="stack"><p><strong>${safe(archive.ref)}</strong> · ${timestamp(archive.at)}</p><p class="hash">SHA-256 ${safe(archive.sha256)}</p>${Array.isArray(archive.manifest) && archive.manifest.length ? `<ul class="mini-list">${archive.manifest.map(entry => `<li>${safe(typeof entry === "string" ? entry : entry.filename || entry.name || entry.path)}</li>`).join("")}</ul>` : ""}${item.seal?.ref ? `<p>用印申请 ${safe(item.seal.ref)}${item.seal.status ? ` ${status(item.seal.status)}` : ""}</p>` : ""}</div>`) : "";
    const ready = item.status === "archive_ready" ? '<div class="strip success"><strong>材料和业务审查已通过</strong><p>归档最终标书后，系统会创建与归档包绑定的用印申请。</p></div>' : "";
    const config = item.input?.quote_id || plan.brief || plan.summary ? panel("方案与配置依据", `${item.input?.quote_id ? `<a class="strong-link" href="${routeLink("quote", item.input.quote_id)}">查看关联报价 ${safe(plan.quote_code || `CPQ-${String(item.input.quote_id).padStart(4, "0")}`)}</a>` : ""}${plan.brief || plan.summary ? `<p>${safe(plan.brief || plan.summary)}</p>` : ""}${review.estimate != null ? `<p class="muted">内部供货估算 ${safe(review.estimate)} 天</p>` : ""}`) : "";
    const matrix = checks.length ? panel("合同条款与原文", `<div class="rule-grid">${checks.map(check => `<article class="rule"><div class="section-heading"><h3>${safe(check.label)}</h3>${status(check.pass ? "passed" : "blocked", check.pass ? "符合" : "需处理")}</div><p>${safe(check.result)}</p>${check.evidence ? `<blockquote>${safe(check.evidence)}</blockquote>` : ""}${check.suggestion ? `<p class="muted">${safe(check.suggestion)}</p>` : ""}</article>`).join("")}</div>`, review.version ? `<span class="version">政策 v${safe(review.version)}</span>` : "") : "";
    const responses = materials.length || docs.missing?.length || docs.deviations?.length ? panel("应答材料", `${materials.length ? `<ul class="mini-list">${materials.map(cert => `<li><strong>${safe(cert.name)}</strong> <span class="muted">${safe(cert.code)} · 有效至 ${safe(cert.expires)}</span></li>`).join("")}</ul>` : ""}${docs.missing?.length ? `<p class="error-text">待补充 ${safe(docs.missing.join("、"))}</p>` : ""}${docs.deviations?.length ? `<details class="details"><summary>查看商务偏离 ${docs.deviations.length} 项</summary><ul class="mini-list">${docs.deviations.map(entry => `<li><strong>${safe(entry.label)}</strong> ${safe(entry.proposed)}</li>`).join("")}</ul></details>` : ""}`) : "";
    const tactics = strategy.strategy ? panel("内部应答建议", `${strategy.profile ? `<p class="muted">${safe(strategy.profile)}</p>` : ""}<p>${safe(strategy.strategy)}</p>`) : "";
    return `<div class="detail-stack">${blockers(item)}${ready}${packageInfo}${config}${matrix}${responses}${tactics}${!checks.length && decision.brief ? panel("审查摘要", `<p>${safe(decision.brief)}</p>`) : ""}</div>`;
}

function policyResult(item) {
    const diff = payload(item, "diff");
    const audience = payload(item, "audience");
    const decision = payload(item, "decision", "verdict");
    const changes = diff.changes || [];
    const members = audience.members || decision.members || [];
    const comparisons = changes.length ? panel("条款对照", table(["规则", `v${safe(diff.previous || "—")}`, `v${safe(diff.version || "2.1")}`, "变更原因"], changes.map(row => [
        `<strong>${safe(row.label)}</strong>`, safe(row.old), safe(row.new), safe(row.reason),
    ]), "政策条款对照")) : "";
    const list = members.length ? panel("定向收件人", table(["姓名", "角色", "项目"], members.map(member => [safe(member.name), safe(roleName(member.role)), safe(projectName(member.project))]), "通知收件人")) : "";
    return `<div class="detail-stack">${blockers(item)}${decision.brief ? `<p class="strip">${safe(decision.brief)}</p>` : ""}${comparisons}${list}</div>`;
}

function renderApprovals(item) {
    const tasks = item.tasks || [];
    if (!tasks.length) return `<section class="panel">${empty("尚未生成审批任务", item.kind === "tender" ? "标书材料归档后生成用印任务。" : "通过流程规则后按授权角色生成任务。")}</section>`;
    return panel(item.kind === "quote" ? "逐设备审批" : "审批任务", `<div class="stack">${tasks.map(task => {
        const line = task.payload?.line || task.payload || {};
        const isQuote = item.kind === "quote";
        const name = task.label || task.line_code || "审批任务";
        const cohort = isQuote && "average_price" in line ? `<p class="muted">${safe(line.segment || "")}客群平均成交单价 ${line.average_price == null ? "无成交样本" : `${currency(line.average_price)}（${safe(line.average_sample_count)} 条）`}${line.approval_reason ? ` · ${safe(line.approval_reason)}` : ""}</p>` : "";
        return `<article class="rule"><div class="section-heading"><div><h3>${safe(name)}</h3><p class="muted">${safe(roleName(task.role))}${task.decided_at ? ` · ${timestamp(task.decided_at)}` : ""}</p></div>${status(task.status, task.status === "approved" ? "已通过" : "")}</div>${isQuote && (line.unit_price != null || line.list_price != null) ? `<p>目录单价 ${currency(line.list_price)} · 拟售单价 ${currency(line.unit_price)} · 数量 ${safe(line.quantity ?? "—")}${line.total != null || line.line_total != null ? ` · 行金额 ${currency(line.total ?? line.line_total)}` : ""}</p>` : ""}${cohort}${line.reason ? `<p class="muted">报价理由 ${safe(line.reason)}</p>` : ""}${task.note ? `<p class="muted">审批备注 ${safe(task.note)}</p>` : ""}${task.can_decide ? `<div class="actions">${button("批准", "decide", "primary", "", `data-task="${safe(task.id)}" data-decision="approve"`)}${button("退回", "decide", "secondary danger-button", "", `data-task="${safe(task.id)}" data-decision="reject"`)}</div>` : ""}</article>`;
    }).join("")}</div>`);
}

function renderInput(item) {
    const input = item.input || {};
    const fields = [["项目范围", projectName(item.project)]];
    if (item.kind === "quote") {
        fields.push(["客户群", input.segment], ["客户预算", currency(input.budget)], ["最晚交付", `${input.deadline ?? "—"} 天`], ["客户需求", input.description]);
        const needs = input.needs || input.quantities;
        if (needs) fields.push(["品类数量", Object.entries(needs).map(([name, value]) => `${name} × ${value}`).join("、")]);
    } else if (item.kind === "tender") {
        fields.push(["对标友商", input.competitor], ["客户合同原文", input.contract]);
    } else {
        fields.push(["发布版本", `v${input.version || "2.1"}`], ["通知范围", projectName(input.notify_project)], ["目标角色", input.audiences?.map(roleName).join("、")]);
    }
    return panel("提报信息", `<div class="detail-stack">${fields.filter(([, value]) => value != null && value !== "").map(([name, value]) => `<div><h4>${name}</h4><p class="pre-wrap">${safe(value)}</p></div>`).join("")}</div>`);
}

function renderTimeline(item) {
    const events = item.events || [];
    if (!events.length) return '<p class="muted">暂无流程记录。</p>';
    return `<ol class="timeline">${events.map(event => `<li><h3>${safe(stageLabels[event.stage] || (event.stage.startsWith("task_") ? "审批签批" : event.agent))}</h3><p>${safe(event.summary)}</p><time class="muted" datetime="${safe(event.at)}">${timestamp(event.at)} · ${safe(event.agent)}</time></li>`).join("")}</ol>`;
}

function aiAdvisory(item) {
    const event = item.events?.find(entry => entry.stage === "codex" || entry.stage.startsWith("codex_"));
    const advice = event?.payload?.codex || event?.payload || item.codex || item.advisory;
    if (!advice) return "";
    const answer = typeof advice === "string" ? advice : advice.text || advice.analysis || advice.answer || advice.advice || event?.summary;
    return answer ? panel(advice.engine === "codex" ? "Codex 辅助说明" : "流程补充说明", `<p class="pre-wrap">${safe(answer)}</p>`) : "";
}

function renderCase(item) {
    const tabs = {result: "业务结果", approvals: "审批任务", input: "提报信息"};
    const taskCount = (item.tasks || []).filter(task => task.status === "pending").length;
    const result = app.tab === "approvals" ? renderApprovals(item) : app.tab === "input" ? renderInput(item)
        : `${item.kind === "quote" ? quoteResult(item) : item.kind === "tender" ? tenderResult(item) : policyResult(item)}${aiAdvisory(item)}`;
    return `<a class="text-button" href="#${item.kind}">${icon("back")}返回${workflows[item.kind].title}</a><div class="page-heading case-title"><div><h1>${safe(item.title)}</h1><div class="case-meta"><span>${safe(item.code || "")}</span><span>${safe(projectName(item.project))}</span>${status(item.status)}${item.final_ref ? `<strong>${safe(item.final_ref)}</strong>` : ""}</div></div><div class="actions">${caseActions(item)}</div></div><div class="subnav" aria-label="事项信息">${Object.entries(tabs).map(([key, name]) => button(`${name}${key === "approvals" && taskCount ? ` (${taskCount})` : ""}`, "case-tab", "", "", `data-tab="${key}" aria-pressed="${app.tab === key}"`)).join("")}</div><section class="split"><div class="detail-stack">${result}</div><aside>${panel("流程记录", renderTimeline(item))}</aside></section>`;
}

function field(title, control, wide = false) {
    return `<label class="field${wide ? " wide" : ""}"><span>${title}</span>${control}</label>`;
}

function inputField(title, name, value, extra = "", wide = false) {
    return field(title, `<input name="${name}" value="${safe(value)}" ${extra}>`, wide);
}

function textareaField(title, name, value, extra = "", wide = true) {
    return field(title, `<textarea name="${name}" ${extra}>${safe(value)}</textarea>`, wide);
}

function options(values, current) {
    return Object.entries(values).map(([value, label]) => `<option value="${safe(value)}" ${String(current ?? "") === value ? "selected" : ""}>${safe(label)}</option>`).join("");
}

const quotePreviewFields = {list_price: "目录单价", average_price: "客群平均成交单价", total: "行小计", production_days: "生产周期", logistics_days: "物流周期", role_label: "预计审批人"};
const quoteSummaryLabels = {name: "设备名称", code: "编码", quantity: "数量", unit_price: "商务单价", total: "商务总价"};

function quoteLineSummary(item, quantity, price) {
    return {
        name: item?.name || "待选择设备",
        code: item?.code || "—",
        quantity: quantity ?? "—",
        unit_price: currency(price),
        total: price == null || quantity == null ? "—" : currency(Math.round(price * 100) * quantity / 100),
    };
}

function refreshQuoteLineSummary(row) {
    const code = row.querySelector('[name="line_code"]').value;
    const item = app.data.resources.catalog.find(product => product.code === code);
    const quantityField = row.querySelector('[name="line_quantity"]');
    const priceField = row.querySelector('[name="line_price"]');
    const quantity = quantityField.value && quantityField.validity.valid ? quantityField.valueAsNumber : null;
    const price = item && priceField.validity.valid
        ? (priceField.value === "" ? item.list_price : priceField.valueAsNumber) : null;
    const values = quoteLineSummary(item, quantity, price);
    row.querySelectorAll("[data-line-summary]").forEach(field => {
        field.textContent = values[field.dataset.lineSummary];
    });
}

function deviceRow(entry = {}) {
    const catalog = app.data.resources?.catalog || [];
    const item = catalog.find(product => product.code === entry.code);
    const devices = [...catalog.filter(product => product.type !== "部件"), ...catalog.filter(product => product.type === "部件")];
    const deviceOptions = `<option value="">请选择设备</option>${devices.map(product => `<option value="${safe(product.code)}" data-price="${safe(product.list_price)}" ${product.code === entry.code ? "selected" : ""}>${safe(product.code)} · ${safe(product.name)}</option>`).join("")}`;
    const value = entry.unit_price ?? (entry.unit_price_cents != null ? entry.unit_price_cents / 100 : "");
    const quantity = entry.quantity ?? 1;
    const price = item ? (value === "" ? item.list_price : Number(value)) : null;
    const summary = quoteLineSummary(item, quantity, price);
    const summaryFields = Object.entries(quoteSummaryLabels).map(([key, label]) =>
        `<span class="quote-summary-field summary-${key}"><span>${label}</span><strong data-line-summary="${key}">${safe(summary[key])}</strong></span>`,
    ).join("");
    return `<details class="editor-line" data-sku="${safe(item?.code || "")}" ${item ? "" : "open"}>
        <summary class="quote-line-summary">${summaryFields}<span class="quote-line-toggle" aria-hidden="true">${icon("chevron")}</span></summary>
        <div class="editor-line-fields"><div class="device-select">${inputField("搜索设备", "line_search", "", 'type="search" placeholder="输入 SKU 或设备名称" autocomplete="off"')}<label class="field"><span>配置 SKU</span><select name="line_code" required>${deviceOptions}</select></label></div>${inputField("数量", "line_quantity", quantity, 'type="number" min="1" max="1000" required')}<label class="field"><span>申请商务单价（元）</span><input type="number" name="line_price" min="0.01" max="1000000000" step="0.01" placeholder="${safe(item ? item.list_price : "目录价")}" value="${safe(value)}"></label>${button(icon("close"), "remove-line", "line-remove icon-button", "", 'aria-label="移除此行"')}<label class="field line-reason"><span>报价理由</span><input name="line_reason" maxlength="250" placeholder="例如批量采购折扣" value="${safe(entry.reason || "")}"></label><dl class="quote-line-preview">${Object.entries(quotePreviewFields).map(([key, label]) => `<div><dt>${label}</dt><dd data-preview="${key}">—</dd></div>`).join("")}</dl></div></details>`;
}

function quoteEditor(data) {
    const explicit = data.lines?.length ? data.lines : [];
    const mode = explicit.length ? "lines" : "recommend";
    const quantities = data.quantities || data.needs || {};
    const quantityControls = Object.fromEntries(["通算", "智算推理", "智算训练", "数通", "无线", "存储", "服务", "延保"].map(category => [category, `<label class="field"><span>${category}</span><input name="quantity_${category}" type="number" min="0" max="1000" value="${safe(quantities[category] ?? "")}" placeholder="0"></label>`]));
    return `<div class="field-grid">${field("客户群", `<select name="segment">${options({"政企": "政企", "互联网": "互联网", "渠道": "渠道"}, data.segment || "政企")}</select>`)}${inputField("客户预算（元）", "budget", data.budget, 'type="number" min="1000" max="1000000000" required')}${inputField("最晚交付（自然日）", "deadline", data.deadline, 'type="number" min="1" max="365" required')}${field("选型方式", `<select name="selection_mode">${options({lines: "按设备填写", recommend: "按需求推荐"}, mode)}</select>`)}${textareaField("客户需求", "description", data.description, 'rows="2" maxlength="800" placeholder="例如通算 4 台、推理 2 台"')}</div>
        <div data-editor-mode="lines" ${mode === "lines" ? "" : "hidden"}><div class="section-heading"><div><h3>报价行</h3><p class="muted">单价留空时采用目录单价。</p></div>${button("添加设备", "add-line", "secondary", "plus")}</div><div id="quote-lines">${(explicit.length ? explicit : [{}]).map(deviceRow).join("")}</div><p class="quote-preview-summary" data-quote-preview role="status"></p></div>
        <div data-editor-mode="recommend" ${mode === "recommend" ? "" : "hidden"}><div class="field-grid">${field("配置偏好", `<select name="preference">${options({auto: "自动推荐", standard: "通算标准型", enhanced: "通算增强型"}, data.preference || "auto")}</select>`)}${inputField("统一调整比例（%）", "adjustment", data.adjustment ?? "", 'type="number" min="-40" max="40" step="0.1" placeholder="留空时按预算估算"')}</div><details class="details" ${Object.keys(quantities).length ? "open" : ""}><summary>指定品类数量</summary><div class="field-grid">${Object.values(quantityControls).join("")}</div></details></div>`;
}

function quoteOptions(project, selected = "") {
    const items = (app.data.cases || []).filter(item => item.kind === "quote" && item.status === "approved" && item.project === project);
    return `<option value="">预审（暂不关联报价）</option>${items.map(item => `<option value="${safe(item.id)}" ${String(item.id) === String(selected) ? "selected" : ""}>${safe(item.code)} · ${safe(item.title)}</option>`).join("")}`;
}

function tenderEditor(data) {
    const competitors = Object.fromEntries((app.data.resources?.competitors || []).map(item => [item.name, item.name]));
    return `<div class="field-grid">${field("关联已授权报价", `<select name="quote_id">${quoteOptions(data.project, data.quote_id)}</select>`, true)}${inputField("预计交付（自然日）", "estimate", data.estimate ?? "", 'type="number" min="1" max="365" placeholder="预审默认 24 天"')}${field("对标友商", `<select name="competitor"><option value="">不指定</option>${options(competitors, data.competitor)}</select>`)}${textareaField("客户合同原文", "contract", data.contract, 'rows="7" maxlength="24000" required')}
        <label class="field wide"><span>导入合同文件（TXT、可复制文字的 PDF 或 DOCX）</span><input name="contract_file" type="file" accept="text/plain,.txt,application/pdf,.pdf,.docx"><span class="muted">单个文件最大 2 MB，读取后可核对正文。</span></label><div id="file-status" class="wide" aria-live="polite"></div></div>`;
}

function policyEditor(data) {
    const roles = app.data.audiences || {sales: "销售", presales: "售前", finance: "商务财务", delivery: "供应交付"};
    const notifyScope = data.notify_project === "" ? "*" : data.notify_project || data.project || "*";
    const memberOptions = Object.fromEntries((app.data.members || []).filter(member => Object.hasOwn(roles, member.role)).map(member => [member.id, `${member.name} · ${projectName(member.project)}`]));
    return `<div class="field-grid">${inputField("候选版本", "version", "v2.1", "readonly")}${field("通知项目范围", scopeSelect("notify_project", notifyScope, true, false))}</div>
        <fieldset class="field box"><legend class="field-label">按角色通知</legend><div class="check-group">${Object.entries(roles).map(([key, label]) => `<label><input type="checkbox" name="audiences" value="${safe(key)}" ${(data.audiences || []).includes(key) ? "checked" : ""}>${safe(label)}</label>`).join("")}</div></fieldset>
        <details class="details"><summary>也可指定收件人</summary><div class="check-group">${Object.entries(memberOptions).map(([key, label]) => `<label><input type="checkbox" name="recipient_ids" value="${safe(key)}" ${(data.recipient_ids || []).includes(key) ? "checked" : ""}>${safe(label)}</label>`).join("")}</div></details>`;
}

function sample(kind, preset, previous) {
    const all = app.data.samples || {};
    const defaultPresets = {quote: "quote", tender: "tender_ok", policy: "policy"};
    const key = preset === "quote-pass" ? "quote" : preset || defaultPresets[kind];
    const starter = all[key]?.input || all[key] || {};
    const selected = selectedMember();
    const project = selected?.project || starter.project || Object.keys(app.data.projects || {})[0];
    if (previous) {
        const {input, project: oldProject, title} = previous;
        return {...input, project: oldProject, title: `${title.slice(0, 66)}（修订）`};
    }
    if (kind === "quote") {
        const lines = key === "quote" ? [
            {code: "SV-G210", quantity: 4, ...(preset === "quote-pass" ? {unit_price: 46332, reason: "批量采购折扣"} : {})},
            {code: "SV-I420", quantity: 2, ...(preset === "quote-pass" ? {unit_price: 143560, reason: "项目批量供货折扣"} : {})},
        ] : starter.lines;
        return {title: `${projectName(project)}报价`, segment: "政企", ...starter, project, lines, budget: 500000, deadline: preset === "quote-pass" ? 24 : 23, description: "通算 4 台、AI 推理 2 台", ...(preset === "quote-pass" ? {title: `${projectName(project)}逐设备报价`} : {})};
    }
    if (kind === "tender") {
        const quote = (app.data.cases || []).find(item => item.kind === "quote" && item.status === "approved" && item.project === project);
        return {title: `${projectName(project)}投标审查`, ...starter, project, quote_id: key === "tender_risk" ? null : quote?.id};
    }
    return {title: "硬件商务政策 v2.1 发布", audiences: ["sales", "presales"], ...starter, project, notify_project: project};
}

function dialogHeader(title, id) {
    return `<header class="dialog-head"><h2 id="${id}">${safe(title)}</h2><div class="actions">${assistantButton()}<button type="button" class="icon-button" data-action="close-dialog" aria-label="关闭">${icon("close")}</button></div></header>`;
}

function caseForm(kind, data, {presetActions = "", previous, draft} = {}) {
    const submit = {quote: "测算并提交", tender: "运行投标审查", policy: "提交发布审批"}[kind];
    return `<form id="case-form" data-kind="${kind}" data-case-id="${previous?.id || ""}" ${draft ? `data-draft-id="${safe(draft.id)}"` : ""} data-key="${crypto.randomUUID?.() || `${Date.now()}-${Math.random()}`}"><div class="${draft ? "draft-editor-body" : "dialog-body"}">${presetActions ? `<div class="actions">${presetActions}</div>` : ""}<div class="field-grid">${inputField("事项名称", "title", data.title, 'maxlength="72" required')}${field(kind === "policy" ? "政策适用范围" : "所属项目", scopeSelect("project", data.project || "*", kind === "policy"))}</div>${kind === "quote" ? quoteEditor(data) : kind === "tender" ? tenderEditor(data) : policyEditor(data)}<p class="error-text" data-form-error role="alert" hidden></p></div><footer class="${draft ? "draft-editor-foot" : "dialog-foot"}">${draft ? "" : button("取消", "close-dialog")}<button class="button primary" type="submit">${submit}</button></footer></form>`;
}

function openEditor(kind, preset, previous, quote) {
    if (!canCreate(kind)) return;
    const data = sample(kind, preset, previous);
    if (quote) {
        data.quote_id = quote.id;
        data.project = quote.project;
        data.estimate = "";
    }
    const presetActions = kind === "quote" ? `${button("23 天样例", "reset-sample", "secondary", "", 'data-preset="quote"')}${button("24 天逐行审批样例", "reset-sample", "secondary", "", 'data-preset="quote-pass"')}`
        : kind === "tender" ? `${button("通过样例", "reset-sample", "secondary", "", 'data-preset="tender_ok"')}${button("风险样例", "reset-sample", "secondary", "", 'data-preset="tender_risk"')}` : "";
    editor.innerHTML = `${dialogHeader(previous ? `修订${workflows[kind].title}事项` : workflows[kind].action, "editor-title")}${caseForm(kind, data, {presetActions, previous})}`;
    updateEditorMode(editor.querySelector("[name=selection_mode]"));
    scheduleQuotePreview(editor.querySelector("#case-form"));
    if (!editor.open) editor.showModal();
    editor.querySelector("[name=title]").focus();
}

function updateEditorMode(select) {
    if (!select) return;
    select.form.querySelectorAll("[data-editor-mode]").forEach(group => {
        group.hidden = group.dataset.editorMode !== select.value;
        group.querySelectorAll("input,select,button").forEach(control => { control.disabled = group.hidden; });
    });
}

const quotePreviews = new WeakMap();

function scheduleQuotePreview(form) {
    if (form?.dataset.kind !== "quote") return;
    clearTimeout(quotePreviews.get(form)?.timer);
    const pending = {};
    quotePreviews.set(form, pending);
    if (form.elements.selection_mode.value !== "lines") return;
    const summary = form.querySelector("[data-quote-preview]");
    const rows = [...form.querySelectorAll(".editor-line")];
    rows.forEach(refreshQuoteLineSummary);
    rows.forEach(row => row.querySelectorAll("[data-preview]").forEach(field => {
        field.textContent = "—";
        field.removeAttribute("title");
    }));
    const input = readInput(form);
    const selected = rows.filter((row, index) => input.lines[index].code && [...row.querySelectorAll('input[type="number"]')].every(field => field.validity.valid));
    const lines = selected.map(row => input.lines[rows.indexOf(row)]);
    summary.textContent = lines.length ? "正在测算…" : "选择设备并填写有效数量后显示测算结果。";
    if (!lines.length) return;
    const isCurrent = () => form.isConnected && quotePreviews.get(form) === pending;
    pending.timer = setTimeout(async () => {
        if (!isCurrent()) return;
        try {
            const result = await request("/api/quote/preview", {project: input.project, segment: input.segment, budget: form.elements.budget.validity.valid ? input.budget : null, deadline: form.elements.deadline.validity.valid ? input.deadline : null, lines});
            if (!isCurrent()) return;
            result.lines.forEach((line, index) => {
                selected[index].querySelectorAll("[data-preview]").forEach(field => {
                    const key = field.dataset.preview;
                    const value = line[key];
                    field.textContent = value == null ? key === "average_price" ? "无同群成交样本" : "—"
                        : key === "average_price" ? `${currency(value)}（${line.average_sample_count} 条）`
                        : key.endsWith("_days") ? `${value} 天` : key === "role_label" ? value : currency(value);
                    if (key === "role_label" && line.approval_reason) field.title = line.approval_reason;
                });
            });
            const blockers = result.blockers?.length ? `。${result.blockers.join("；")}` : "";
            const scope = selected.length === rows.length ? "合计" : "已填写行合计";
            summary.textContent = `${scope} ${currency(result.total)} · 预计交付 ${result.lead_days} 天${blockers}`;
        } catch (error) {
            if (isCurrent()) summary.textContent = `暂未取得报价预览。${error.message}`;
        }
    }, 200);
}

function readInput(form) {
    const data = new FormData(form);
    const type = form.dataset.kind;
    const number = name => data.get(name) !== "" && data.has(name) ? Number(data.get(name)) : null;
    const result = {title: data.get("title"), project: data.get("project") === "*" ? "" : data.get("project")};
    if (type === "quote") {
        Object.assign(result, {description: data.get("description"), segment: data.get("segment"), budget: number("budget"), deadline: number("deadline"), preference: data.get("preference") || "auto", adjustment: number("adjustment")});
        if (data.get("selection_mode") === "lines") {
            result.lines = [...form.querySelectorAll(".editor-line")].map(row => {
                const value = name => row.querySelector(`[name="line_${name}"]`).value;
                return {code: value("code"), quantity: Number(value("quantity")), ...(value("price") ? {unit_price: Number(value("price"))} : {}), ...(value("reason").trim() ? {reason: value("reason").trim()} : {})};
            });
            if (!result.lines.length) throw new Error("请添加至少一条报价行。");
        } else {
            result.quantities = Object.fromEntries([...data.entries()].filter(([name, value]) => name.startsWith("quantity_") && value !== "").map(([name, value]) => [name.slice(9), Number(value)]));
        }
    } else if (type === "tender") {
        Object.assign(result, {contract: data.get("contract"), competitor: data.get("competitor"), quote_id: number("quote_id")});
        if (number("estimate") != null) result.estimate = number("estimate");
    } else {
        Object.assign(result, {notify_project: data.get("notify_project") === "*" ? "" : data.get("notify_project"), audiences: data.getAll("audiences"), recipient_ids: data.getAll("recipient_ids")});
        if (!result.audiences.length && !result.recipient_ids.length) throw new Error("请选择至少一个收件角色或收件人。");
    }
    return result;
}

function showFormError(form, message) {
    const error = form.querySelector("[data-form-error]");
    error.textContent = message;
    error.hidden = !message;
    if (message) error.scrollIntoView({block: "nearest"});
}

async function refreshData() {
    app.data = await request("/api/bootstrap");
    app.inbox = await request("/api/inbox").catch(() => null);
}

function renderDraft(draft) {
    const rows = (draft.lines || []).map(item => [
        `<strong>${safe(item.name)}</strong>`, safe(item.code), safe(item.spec), safe(item.quantity),
        currency(item.unit_price), currency(item.total), item.lead_days == null ? "—" : `${safe(item.lead_days)} 天`
    ]);
    const editable = canCreate() && draft.quote_input && !draft.submitted_case_id;
    const actions = draft.submitted_case_id ? link("打开已提交报价", routeLink("quote", draft.submitted_case_id), "primary", "arrow") : "";
    const back = pathId(draft.conversation_id) ? routeLink("chat", draft.conversation_id) : "#chat";
    const blockers = (draft.blockers || []).map(item => `<li>${safe(item.message || item.label || item)}</li>`).join("");
    const sources = (draft.sources || []).map(item => `<li>${safe([item.title || item.name || item.label || item.code, item.detail || item.text || item.note].filter(Boolean).join(" · ") || (typeof item === "string" ? item : Object.values(item).filter(value => typeof value === "string").join(" · ")))}</li>`).join("");
    const facts = [["方案金额", currency(draft.total)], ["预计供货", draft.lead_days == null ? "待确认" : `${draft.lead_days} 天`], ["客户预算", draft.budget == null ? "待补充" : currency(draft.budget)], ["要求交付", draft.deadline == null ? "待补充" : `${draft.deadline} 天`]];
    return `<div class="draft-review"><div class="draft-nav"><a class="text-button" href="#quote">${icon("back")}配置报价</a><a class="text-button" href="${safe(back)}">${icon("sparkle")}返回对话</a></div>
        ${heading(draft.title || "配置方案", draft.description || projectName(draft.project), actions)}
        ${editable ? "" : `<dl class="draft-facts">${facts.map(([label, value]) => `<div><dt>${label}</dt><dd>${safe(value)}</dd></div>`).join("")}</dl>`}
        ${blockers ? `<section class="strip alert"><h2>${editable ? "草稿生成时的待核对事项" : "待核对事项"}</h2><ul>${blockers}</ul></section>` : ""}
        ${editable ? panel("配置与报价", caseForm("quote", draft.quote_input, {draft})) : panel("设备明细", rows.length ? table(["设备名称", "SKU", "规格", "数量", "拟售单价", "小计", "预计供货"], rows, "配置设备明细") : empty("暂无可选设备"))}
        ${sources ? panel("选型依据", `<ul class="draft-sources">${sources}</ul>`) : ""}
    </div>`;
}

function renderChat() {
    const state = app.route.chatId ? chat.sessions.get(app.route.chatId) : (chat.blank ||= chatState());
    if (state) renderAssistant(main, assistantContext(), false, state);
    else if (app.routeError) main.innerHTML = `<section class="panel">${empty("无法打开对话", app.routeError, link("返回对话", "#chat"))}</section>`;
    else main.innerHTML = '<p class="initial-status" role="status">正在读取对话…</p>';
}

function render() {
    renderShell();
    if (!app.data) return;
    const {page, id, draftId} = app.route;
    main.classList.toggle("chat-main", page === "chat");
    if (page === "chat") {
        renderChat();
    } else if (draftId) {
        main.innerHTML = app.draft ? renderDraft(app.draft) : app.routeError ? `<section class="panel">${empty("无法打开配置方案", app.routeError, link("返回配置报价", "#quote"))}</section>` : '<p class="initial-status" role="status">正在读取配置方案…</p>';
        updateEditorMode(main.querySelector("[name=selection_mode]"));
        scheduleQuotePreview(main.querySelector("#case-form"));
    } else if (id) {
        main.innerHTML = app.detail ? renderCase(app.detail) : '<p class="initial-status" role="status">正在读取事项…</p>';
    } else if (page === "policy") {
        renderPolicy();
    } else if (page === "overview") {
        main.innerHTML = renderOverview();
    } else if (page === "inbox") {
        main.innerHTML = app.inbox ? renderInbox() : `<section class="panel">${empty("待办加载失败", "可以重新读取当前身份的任务。", button("重试", "reload"))}</section>`;
    } else if (page === "resources") {
        main.innerHTML = renderResources();
    } else {
        main.innerHTML = renderWorkflow(page);
    }
    main.setAttribute("aria-busy", (id && !app.detail || draftId && !app.draft || app.route.chatId && !chat.sessions.has(app.route.chatId)) && !app.routeError ? "true" : "false");
}

async function readRoute(focus = false) {
    if (assistantPanel.open) assistantPanel.close();
    app.route = currentHash();
    const route = app.route;
    app.detail = null;
    app.draft = null;
    policy.source = null;
    app.routeError = "";
    app.tab = "result";
    render();
    if (route.page === "chat") void loadChatHistory();
    if (route.sourceId) {
        try {
            const {source} = await request(`/api/policy/sources/${route.sourceId}`);
            if (app.route !== route) return;
            policy.source = source;
        } catch (error) {
            if (app.route !== route) return;
            app.routeError = error.message;
        }
        render();
    }
    if (route.draftId || route.chatId && !chat.sessions.has(route.chatId)) {
        try {
            const result = await request(route.draftId ? `/api/config-drafts/${route.draftId}` : `/api/conversations/${route.chatId}`);
            if (app.route !== route) return;
            if (route.draftId) app.draft = result;
            else chat.sessions.set(route.chatId, chatState({...result, id: String(result.id)}));
        } catch (error) {
            if (app.route !== route) return;
            app.routeError = error.message;
        }
        render();
    }
    if (route.id) {
        try {
            const item = await request(`/api/cases/${route.id}`);
            if (app.route !== route) return;
            app.detail = item.case || item;
            render();
        } catch (error) {
            if (app.route !== route) return;
            const message = safe(error.message);
            main.innerHTML = `${heading("无法打开事项", error.message)}<div class="actions">${link(`返回${navLabels[route.page]}`, routeLink(route.page), "secondary", "back")}</div><span class="sr-only" role="alert">${message}</span>`;
            main.setAttribute("aria-busy", "false");
        }
    }
    if (focus) main.focus();
}

async function start() {
    renderShell();
    main.setAttribute("aria-busy", "true");
    try {
        await refreshData();
        await readRoute();
    } catch (error) {
        main.innerHTML = `<div class="panel">${empty("工作台载入失败", error.message, button("重试", "reload"))}</div>`;
        main.setAttribute("aria-busy", "false");
    }
}

function openTask(taskId, decision) {
    const task = app.detail?.tasks?.find(item => String(item.id) === String(taskId));
    if (!task?.can_decide) return;
    app.selectedTask = {caseId: app.detail.id, task, decision};
    const approved = decision === "approve";
    const label = approved ? "批准" : "退回";
    taskDialog.innerHTML = `${dialogHeader(`${label}审批任务`, "task-dialog-title")}<form id="decision-form"><div class="dialog-body"><p><strong>${safe(task.label || task.line_code || app.detail.title)}</strong></p>${textareaField(approved ? "审批备注（选填）" : "退回原因", "note", "", `maxlength="800" rows="3" ${approved ? "" : "required"}`)}<p class="error-text" data-form-error role="alert" hidden></p></div><footer class="dialog-foot">${button("取消", "close-dialog")}<button class="button primary" type="submit">确认${label}</button></footer></form>`;
    taskDialog.showModal();
}

async function commitForm(form, submitter, run) {
    if (form.getAttribute("aria-busy") === "true") return;
    form.setAttribute("aria-busy", "true");
    const buttonText = submitter?.textContent;
    if (submitter) {
        submitter.disabled = true;
        submitter.textContent = "正在处理…";
    }
    showFormError(form, "");
    try {
        await run();
    } catch (error) {
        showFormError(form, error.message);
    } finally {
        form.removeAttribute("aria-busy");
        if (submitter) {
            submitter.disabled = false;
            submitter.textContent = buttonText;
        }
    }
}

async function submitCase(form, submitter) {
    await commitForm(form, submitter, async () => {
        const input = readInput(form);
        const kind = form.dataset.kind;
        const result = await request("/api/cases", {kind, input, client_key: form.dataset.key, ...(form.dataset.draftId ? {draft_id: Number(form.dataset.draftId)} : {})});
        const item = result.case || result;
        form.closest("dialog")?.close();
        toast("事项已提交");
        await refreshData().catch(error => toast(error.message, true));
        window.location.hash = routeLink(kind, item.id);
        if (app.route.id === item.id) await readRoute(true);
    });
}

async function submitDecision(form, submitter) {
    const selected = app.selectedTask;
    if (!selected) return;
    await commitForm(form, submitter, async () => {
        const data = new FormData(form);
        const result = await request(`/api/cases/${selected.caseId}/decisions`, {task_id: selected.task.id, action: selected.decision, note: data.get("note")});
        taskDialog.close();
        toast(selected.decision === "approve" ? "已登记批准" : "已退回事项");
        await refreshData().catch(error => toast(error.message, true));
        if (app.route.id === selected.caseId) {
            app.detail = result.case || result;
            app.tab = "approvals";
            render();
        }
    });
}

window.addEventListener("hashchange", () => {
    if (window.location.hash !== "#main" && app.data) void readRoute(true);
});

document.addEventListener("click", async event => {
    if (event.target.closest(".skip-link")) {
        event.preventDefault();
        main.focus();
        return;
    }
    const control = event.target.closest("button[data-action]");
    if (!control) return;
    const {action, kind, preset, tab, task, decision} = control.dataset;
    if (action === "open-assistant") {
        renderAssistant(assistantPanel, assistantContext(control), true);
        assistantPanel.showModal();
        assistantPanel.querySelector("textarea").focus();
    } else if (action === "close-assistant") assistantPanel.close();
    else if (action === "new-chat" && !chat.creating) {
        const source = app.route;
        chat.creating = control.disabled = true;
        try {
            const id = await createConversation(chatState());
            if (id && app.route === source) window.location.hash = routeLink("chat", id);
        } catch (error) {
            toast(error.message, true);
        } finally {
            chat.creating = control.disabled = false;
        }
    } else if (action === "new-case") openEditor(kind, preset);
    else if (action === "new-tender") openEditor("tender", "tender_ok", null, app.detail);
    else if (action === "revise" && app.detail) openEditor(app.detail.kind, null, app.detail);
    else if (action === "reset-sample") openEditor(editor.querySelector("#case-form").dataset.kind, preset);
    else if (action === "close-dialog") {
        const dialog = control.closest("dialog");
        if (dialog !== policyAuth || !dialog.querySelector('form[aria-busy="true"]')) dialog.close();
    }
    else if (action === "add-line") {
        const lines = control.form.querySelector("#quote-lines");
        lines.insertAdjacentHTML("beforeend", deviceRow());
        lines.lastElementChild.querySelector("[name=line_search]").focus();
        scheduleQuotePreview(control.form);
    } else if (action === "remove-line") {
        const form = control.form;
        const row = control.closest(".editor-line");
        if (row.parentElement.childElementCount === 1) {
            row.querySelector("select").value = "";
            row.dataset.sku = "";
            const search = row.querySelector("[name=line_search]");
            search.value = "";
            filterDeviceOptions(search);
            row.querySelector("input[name=line_price]").value = "";
            row.querySelector("input[name=line_price]").placeholder = "目录价";
            row.querySelector("input[name=line_reason]").value = "";
            search.focus();
        } else {
            const next = row.nextElementSibling || row.previousElementSibling;
            row.remove();
            next.querySelector("summary").focus();
        }
        scheduleQuotePreview(form);
    } else if (action === "decide") {
        openTask(task, decision);
    } else if (action === "case-tab" || action === "resource-tab") {
        if (action === "case-tab") app.tab = tab;
        else app.resource = tab;
        render();
        main.querySelector(`button[data-action="${action}"][data-tab="${tab}"]`)?.focus();
    } else if (action === "archive" && app.detail) {
        const id = app.detail.id;
        control.disabled = true;
        try {
            const result = await request(`/api/cases/${id}/archive`, {});
            await refreshData().catch(error => toast(error.message, true));
            if (app.route.id === id) {
                app.detail = result.case || result;
                render();
            }
            toast("标书已归档，用印待办已生成");
        } catch (error) {
            control.disabled = false;
            toast(error.message, true);
        }
    } else if (action === "reload") {
        await start();
    }
});

document.addEventListener("change", async event => {
    const control = event.target;
    if (control.id === "identity") {
        const member = control.selectedOptions[0];
        const selection = {role: member.dataset.role, member_id: member.value};
        if (selection.member_id === selectedMember()?.id) return;
        if (selection.role === "policy_director") {
            control.value = selectedMember()?.id || "";
            policyAuth.innerHTML = `<header class="dialog-head"><h2 id="policy-auth-title">验证政策决策层身份</h2></header>
                <form id="policy-auth-form"><div class="dialog-body"><p>${safe(member.textContent)}</p>
                    ${inputField("政策发布口令", "policy_pin", "", 'type="password" autocomplete="off" maxlength="128" required')}
                    <p class="error-text" data-form-error role="alert" hidden></p>
                </div><footer class="dialog-foot">${button("取消", "close-dialog")}<button class="button primary" type="submit">验证并切换</button></footer></form>`;
            const form = policyAuth.querySelector("form");
            form.addEventListener("submit", event => {
                event.preventDefault();
                void commitForm(form, event.submitter, async () => {
                    await request("/api/session", {...selection, policy_pin: form.elements.policy_pin.value});
                    form.reset();
                    policyAuth.close();
                    await finishIdentitySwitch().catch(error => toast(error.message, true));
                });
            });
            policyAuth.showModal();
            form.elements.policy_pin.focus();
            return;
        }
        control.disabled = true;
        try {
            await request("/api/session", selection);
            await finishIdentitySwitch();
        } catch (error) {
            toast(error.message, true);
            renderShell();
        }
    } else if (control.name === "policy_project") {
        policy.project = control.value;
        policy.query = control.form.elements.q.value.trim();
        renderPolicy();
        main.querySelector('[name="policy_project"]')?.focus();
    } else if (control.dataset.filter) {
        app.filters[control.dataset.filter] = control.value;
        render();
        main.querySelector(`select[data-filter="${control.dataset.filter}"]`)?.focus();
    } else if (control.name === "selection_mode") {
        updateEditorMode(control);
        scheduleQuotePreview(control.form);
    } else if (control.name === "line_code") {
        const row = control.closest(".editor-line");
        const price = row.querySelector("[name=line_price]");
        if (row.dataset.sku !== control.value) {
            price.value = "";
            row.querySelector("[name=line_reason]").value = "";
            row.dataset.sku = control.value;
        }
        price.placeholder = control.selectedOptions[0]?.dataset.price || "目录价";
        filterDeviceOptions(row.querySelector("[name=line_search]"));
        scheduleQuotePreview(control.form);
    } else if (["segment", "project"].includes(control.name) && control.form?.dataset.kind === "quote") {
        scheduleQuotePreview(control.form);
    } else if (control.name === "project" && control.form?.dataset.kind === "tender") {
        control.form.querySelector("[name=quote_id]").innerHTML = quoteOptions(control.value);
    } else if (control.name === "contract_file" && control.files?.length) {
        const file = control.files[0];
        const form = control.form;
        const target = form.querySelector("#file-status");
        if (file.size > 2 * 1024 * 1024) {
            target.innerHTML = '<p class="strip alert">文件超过 2 MB。</p>';
            control.value = "";
            return;
        }
        const upload = new FormData();
        upload.set("file", file);
        target.innerHTML = '<p class="muted">正在提取正文…</p>';
        try {
            const response = await fetch("/api/tender/document", {method: "POST", body: upload});
            const result = await response.json().catch(() => null);
            if (!response.ok || !result?.text) throw new Error(result?.error || "无法提取正文，请核对文件后重试。");
            if (control.files[0] !== file) return;
            form.elements.contract.value = result.text;
            target.innerHTML = `<div class="strip ${result.warnings?.length ? "alert" : "success"}"><p>${safe(result.filename || file.name)} · 已读取 ${safe(result.char_count || result.text.length)} 字</p>${result.warnings?.length ? `<ul>${result.warnings.map(warning => `<li>${safe(warning)}</li>`).join("")}</ul><label class="check-label"><input type="checkbox" required>我已核对警告并补全适用条款</label>` : ""}</div>`;
        } catch (error) {
            if (control.files[0] === file) target.innerHTML = `<p class="strip alert">${safe(error.message)}</p>`;
        }
    }
});

policyAuth.addEventListener("close", () => policyAuth.replaceChildren());
policyAuth.addEventListener("cancel", event => {
    if (policyAuth.querySelector('form[aria-busy="true"]')) event.preventDefault();
});

async function finishIdentitySwitch() {
    chat.sessions.clear();
    chat.list = [];
    chat.blank = null;
    chat.error = "";
    assistantSessions.clear();
    policy.project = "";
    policy.query = "";
    if (app.route.chatId || app.route.draftId) window.history.replaceState(null, "", "#chat");
    if (app.route.page === "policy" && (app.route.id || app.route.sourceId)) window.history.replaceState(null, "", "#policy");
    await refreshData();
    await readRoute();
    document.querySelector("#identity")?.focus();
    toast("已切换演示身份");
}

function filterDeviceOptions(search) {
    const term = search.value.toLocaleLowerCase().trim();
    const select = search.closest(".editor-line").querySelector("select");
    Array.from(select.options).forEach(option => {
        option.hidden = Boolean(option.value && !option.selected && !option.textContent.toLocaleLowerCase().includes(term));
        option.disabled = option.hidden;
    });
}

document.addEventListener("input", event => {
    const control = event.target;
    if (control.name === "line_search") filterDeviceOptions(control);
    else if (["line_price", "line_quantity", "line_reason", "budget", "deadline"].includes(control.name)) scheduleQuotePreview(control.form);
    if (event.target.id !== "catalog-search") return;
    const term = event.target.value.toLocaleLowerCase().trim();
    const rows = main.querySelectorAll("#catalog-rows tbody tr");
    rows.forEach(row => { row.hidden = !row.textContent.toLocaleLowerCase().includes(term); });
});

document.addEventListener("toggle", async event => {
    const id = event.target.dataset?.notice;
    if (!id || !event.target.open) return;
    const notice = app.inbox?.notifications?.find(item => String(item.case_id) === id);
    if (!notice || notice.read_at) return;
    try {
        await request(`/api/inbox/${id}/read`, {});
        notice.read_at = new Date().toISOString();
        event.target.querySelector(".local-dot")?.remove();
        const unreadCounter = document.querySelector("#inbox-unread");
        if (unreadCounter) unreadCounter.textContent = `${app.inbox.notifications.filter(item => !item.read_at).length} 条未读`;
        renderShell();
    } catch (error) {
        toast(error.message, true);
    }
}, true);

document.addEventListener("invalid", event => {
    const row = event.target.closest?.(".editor-line");
    if (row) row.open = true;
}, true);

document.addEventListener("submit", event => {
    const form = event.target;
    if (form.id === "case-form") {
        event.preventDefault();
        void submitCase(form, event.submitter);
    } else if (form.id === "decision-form") {
        event.preventDefault();
        void submitDecision(form, event.submitter);
    } else if (form.id === "policy-search") {
        event.preventDefault();
        policy.query = form.elements.q.value.trim();
        void loadPolicyResults();
    }
});

void start();
