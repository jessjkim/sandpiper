const statusEl = document.getElementById("status");
const searchInput = document.getElementById("searchInput");
const customerTbody = document.getElementById("customerTbody");
const customerEmpty = document.getElementById("customerEmpty");
const diagnosticsEl = document.getElementById("diagnostics");
const detailPanel = document.getElementById("detailPanel");

let customers = [];
let selectedCustomerId = null;
let selectedTicketId = null;

function setStatus(message) {
  statusEl.textContent = message || "";
}

function money(amount) {
  const n = Number(amount);
  if (Number.isNaN(n)) return String(amount ?? "");
  return new Intl.NumberFormat(undefined, { style: "currency", currency: "USD" }).format(n);
}

function fmt(v) {
  if (v === null || v === undefined) return "—";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return String(v);
}

async function apiGet(path) {
  const res = await fetch(path, { headers: { Accept: "application/json" } });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

async function apiPost(path, body) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: body ? JSON.stringify(body) : "{}",
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function accountBadge(status) {
  const s = String(status || "").toLowerCase();
  let cls = "badge";
  if (["active", "good", "paid"].includes(s)) cls += " badge--good";
  else if (["past_due", "past-due", "delinquent", "hold", "suspended"].includes(s)) cls += " badge--warn";
  else if (["closed", "fraud", "banned"].includes(s)) cls += " badge--bad";
  return `<span class="${cls}">${fmt(status)}</span>`;
}

function reimbursedBadge(reimbursed) {
  const cls = reimbursed ? "badge badge--good" : "badge badge--warn";
  return `<span class="${cls}">${reimbursed ? "Reimbursed" : "Not reimbursed"}</span>`;
}

function renderCustomers() {
  customerTbody.innerHTML = "";
  customerEmpty.hidden = customers.length > 0;

  for (const c of customers) {
    const tr = document.createElement("tr");
    tr.className = "row" + (c.id === selectedCustomerId ? " selected" : "");
    tr.dataset.id = String(c.id);
    tr.innerHTML = `
      <td>${escapeHtml(c.name)}</td>
      <td class="muted">${escapeHtml(c.email)}</td>
      <td class="num">${fmt(c.age)}</td>
      <td>${accountBadge(c.account_status)}</td>
      <td class="num">${money(c.amount_owed)}</td>
      <td>${reimbursedBadge(Boolean(c.reimbursed))}</td>
    `;
    tr.addEventListener("click", () => selectCustomer(c.id));
    customerTbody.appendChild(tr);
  }
}

function escapeHtml(s) {
  return String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

async function loadCustomers(search) {
  setStatus("Loading customers…");
  try {
    const data = await apiGet(`/api/customers?search=${encodeURIComponent(search || "")}`);
    customers = data.customers || [];
    renderCustomers();
    diagnosticsEl.hidden = true;
    setStatus(customers.length ? `Loaded ${customers.length} customers` : "No customers found");
  } catch (e) {
    customers = [];
    renderCustomers();
    setStatus(e.message);
    diagnosticsEl.hidden = false;
    diagnosticsEl.innerHTML = `
      <div style="display:grid; gap:10px;">
        <div><strong>Can’t load customers.</strong> This usually means Postgres isn’t connected, the table is missing, or permissions/RLS are blocking access.</div>
        <button class="btn" id="btnDiag">Run connection check</button>
        <div id="diagOut" class="muted" style="white-space:pre-wrap;"></div>
      </div>
    `;
    document.getElementById("btnDiag").addEventListener("click", runDiagnostics);
  }
}

async function runDiagnostics() {
  const out = document.getElementById("diagOut");
  out.textContent = "Checking…";
  try {
    const data = await apiGet("/api/health");
    out.textContent = JSON.stringify(data, null, 2);
  } catch (e) {
    out.textContent = e.message;
  }
}

async function selectCustomer(customerId) {
  selectedCustomerId = customerId;
  selectedTicketId = null;
  renderCustomers();
  setStatus("Loading customer…");

  try {
    const { customer } = await apiGet(`/api/customers/${customerId}`);
    const tickets = await loadTickets(customer.email);
    renderDetail(customer, tickets);
    setStatus("Ready");
  } catch (e) {
    detailPanel.innerHTML = `<div class="empty">${escapeHtml(e.message)}</div>`;
    setStatus(e.message);
  }
}

async function loadTickets(email) {
  try {
    const data = await apiGet(`/api/tickets?email=${encodeURIComponent(email)}`);
    return data.tickets || [];
  } catch (e) {
    return { error: e.message, tickets: [] };
  }
}

function ticketRow(t, selected) {
  const id = escapeHtml(t.id);
  const subject = escapeHtml(t.subject || "(no subject)");
  const description = escapeHtml((t.description || "").replace(/\s+/g, " ").trim());
  const status = escapeHtml(t.status || "");
  const cls = "ticket-list__row" + (selected ? " selected" : "");
  return `<div class="${cls}" data-ticket-id="${id}">
    <div>#${id}</div>
    <div class="ticket-subject">
      <div class="ticket-subject__title">${subject}</div>
      <div class="ticket-subject__desc">${description || "—"}</div>
    </div>
    <div class="badge">${status}</div>
  </div>`;
}

function renderDetail(customer, ticketsResult) {
  const tickets = Array.isArray(ticketsResult) ? ticketsResult : ticketsResult.tickets;
  const ticketError = Array.isArray(ticketsResult) ? "" : ticketsResult.error;

  if (tickets.length) selectedTicketId = selectedTicketId ?? tickets[0].id;

  const ticketHtml = tickets.length
    ? `
      <div class="ticket-list" id="ticketList">
        <div class="ticket-list__head">
          <div>ID</div><div>Subject</div><div>Status</div>
        </div>
        ${tickets.map((t) => ticketRow(t, t.id === selectedTicketId)).join("")}
      </div>
    `
    : `<div class="empty">No open Zendesk tickets found for this customer.</div>`;

  const ticketsNote = ticketError
    ? `<div class="empty">Tickets unavailable: ${escapeHtml(ticketError)}</div>`
    : ticketHtml;

  detailPanel.innerHTML = `
    <div class="grid">
      <div class="actions">
        <div class="actions__group">
          <div class="label">Reimbursement</div>
          <button class="btn btn--primary" id="btnReimburse">
            ${customer.reimbursed ? "Unmark as Reimbursed" : "Mark as Reimbursed"}
          </button>
        </div>
        <div class="actions__group">
          <div class="label">Amount owed</div>
          <div style="display:flex; gap:10px; align-items:center;">
            <input id="amountInput" type="text" inputmode="decimal" value="${escapeHtml(customer.amount_owed)}" />
            <button class="btn" id="btnSaveAmount">Save</button>
          </div>
        </div>
        <div class="actions__group">
          <div class="label">Support ticket</div>
          <button class="btn btn--danger" id="btnCloseTicket" ${tickets.length ? "" : "disabled"}>
            Close Ticket
          </button>
        </div>
      </div>

      <div class="kv">
        <div class="kv__k">ID</div><div class="kv__v">${fmt(customer.id)}</div>
        <div class="kv__k">Name</div><div class="kv__v">${escapeHtml(customer.name)}</div>
        <div class="kv__k">Email</div><div class="kv__v">${escapeHtml(customer.email)}</div>
        <div class="kv__k">Age</div><div class="kv__v">${fmt(customer.age)}</div>
        <div class="kv__k">Account status</div><div class="kv__v">${accountBadge(customer.account_status)}</div>
        <div class="kv__k">Amount owed</div><div class="kv__v">${money(customer.amount_owed)}</div>
        <div class="kv__k">Reimbursed</div><div class="kv__v">${reimbursedBadge(Boolean(customer.reimbursed))}</div>
        <div class="kv__k">Created</div><div class="kv__v">${fmt(customer.created_at)}</div>
      </div>

      <div class="grid">
        <div class="panel__title">Open support tickets</div>
        ${ticketsNote}
      </div>
    </div>
  `;

  document.getElementById("btnReimburse").addEventListener("click", () =>
    setReimbursed(customer.id, !customer.reimbursed)
  );
  document.getElementById("btnSaveAmount").addEventListener("click", () => updateAmountOwed(customer.id));
  document.getElementById("btnCloseTicket").addEventListener("click", () => closeSelectedTicket());

  const ticketList = document.getElementById("ticketList");
  if (ticketList) {
    ticketList.querySelectorAll("[data-ticket-id]").forEach((row) => {
      row.addEventListener("click", () => {
        selectedTicketId = Number(row.dataset.ticketId);
        renderDetail(customer, tickets);
      });
    });
  }
}

async function setReimbursed(customerId, reimbursed) {
  setStatus(reimbursed ? "Marking reimbursed…" : "Unmarking reimbursed…");
  try {
    let customer;
    if (reimbursed) {
      ({ customer } = await apiPost(`/api/customers/${customerId}/reimbursed`));
    } else {
      ({ customer } = await apiPost(`/api/customers/${customerId}/reimbursed/set`, { reimbursed: false }));
    }
    await refreshSelected(customer.id);
    setStatus(reimbursed ? "Marked as reimbursed" : "Unmarked as reimbursed");
  } catch (e) {
    setStatus(e.message);
  }
}

async function updateAmountOwed(customerId) {
  const amountInput = document.getElementById("amountInput");
  const raw = (amountInput?.value || "").trim();
  if (!raw) {
    setStatus("Enter an amount owed");
    return;
  }
  setStatus("Updating amount owed…");
  try {
    const { customer } = await apiPost(`/api/customers/${customerId}/amount_owed`, { amount_owed: raw });
    await refreshSelected(customer.id);
    setStatus("Amount owed updated");
  } catch (e) {
    setStatus(e.message);
  }
}

async function closeSelectedTicket() {
  if (!selectedTicketId || !selectedCustomerId) return;
  setStatus(`Closing ticket #${selectedTicketId}…`);
  try {
    await apiPost(`/api/tickets/${selectedTicketId}/close`);
    await refreshSelected(selectedCustomerId);
    setStatus(`Ticket #${selectedTicketId} closed`);
  } catch (e) {
    setStatus(e.message);
  }
}

async function refreshSelected(customerId) {
  const { customer } = await apiGet(`/api/customers/${customerId}`);
  const tickets = await loadTickets(customer.email);
  customers = customers.map((c) => (c.id === customer.id ? customer : c));
  renderCustomers();
  renderDetail(customer, tickets);
}

let searchTimer = null;
searchInput.addEventListener("input", () => {
  const value = searchInput.value;
  if (searchTimer) window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => loadCustomers(value), 180);
});

loadCustomers("");
