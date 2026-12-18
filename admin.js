/* Admin console */
(function () {
  if (!Auth.token || !Auth.user) return (location.href = "/");
  if (Auth.user.role !== "admin") return (location.href = "/user.html");
  $("#who").textContent = "@" + Auth.user.username;
  $("#logout").onclick = Auth.logout;

  const views = ["overview", "interviews", "slots", "candidates", "payments"];
  function go(view) {
    if (!views.includes(view)) view = "overview";
    $$("#nav button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    $$("main > section").forEach((s) => s.classList.toggle("hidden", s.dataset.section !== view));
    history.replaceState(null, "", "#" + view);
    ({ overview: loadOverview, interviews: loadInterviews, slots: loadSlots, candidates: loadCandidates, payments: loadPayments })[view]();
  }
  $$("#nav button").forEach((b) => (b.onclick = () => go(b.dataset.view)));
  document.addEventListener("click", (e) => { const a = e.target.closest("[data-go]"); if (a) { e.preventDefault(); go(a.dataset.go); } });

  /* ================================================================ OVERVIEW */
  async function loadOverview() {
    try {
      const [s, iv] = await Promise.all([api("/admin/stats"), api("/admin/interviews?status=booked")]);
      const cards = [
        ["Candidates", s.candidates], ["Tests passed", `${s.tests_passed} / ${s.tests_taken}`], ["Upcoming tests", s.tests_upcoming],
        ["Revenue", rupees(s.revenue)], ["Upcoming interviews", s.interviews_upcoming], ["Details not sent", s.interviews_pending_mail],
        ["Completed interviews", s.interviews_completed], ["Open slots", s.open_slots],
      ];
      $("#stats").innerHTML = cards.map(([l, n]) => `<div class="card stat"><div class="num">${n}</div><div class="lbl">${esc(l)}</div></div>`).join("");
      $("#pending-mail").innerHTML = interviewTable(iv.interviews, true);
      wireInterviewActions($("#pending-mail"), iv.interviews, loadOverview);
    } catch (e) { toast(e.message, "error"); }
  }

  /* ================================================================ INTERVIEWS */
  $("#iv-filter").onchange = loadInterviews;
  async function loadInterviews() {
    try {
      const st = $("#iv-filter").value;
      const d = await api("/admin/interviews" + (st ? "?status=" + st : ""));
      $("#iv-table").innerHTML = interviewTable(d.interviews);
      wireInterviewActions($("#iv-table"), d.interviews, loadInterviews);
    } catch (e) { toast(e.message, "error"); }
  }

  function interviewTable(rows, compact = false) {
    if (!rows.length) return `<div class="empty">${compact ? "All caught up – every booked interview has its details sent." : "No interviews."}</div>`;
    return `<div class="table-wrap"><table><thead><tr><th>Booking</th><th>Candidate</th><th>Role</th><th>When</th><th>Interviewer</th><th>Fee</th><th>Status</th><th>Rating</th><th></th></tr></thead><tbody>
      ${rows.map((i) => `<tr>
        <td>${esc(i.booking_ref)}<div class="small muted">Attempt #${i.attempt_no}</div></td>
        <td><a href="#" data-cand="${i.user_id}">${esc(i.candidate_name || i.username)}</a><div class="small muted">${esc(i.candidate_email || "no email")}</div></td>
        <td>${esc(i.role || "-")}</td>
        <td>${fmtDateTime(i.start_at)}<div class="small muted">${i.duration_min} min</div></td>
        <td>${esc(i.interviewer_name)}</td>
        <td>${i.amount ? rupees(i.amount) : "—"}</td>
        <td>${badge(i.status)}${i.mail_sent_at ? `<div class="small muted">Mailed ${fmtDate(i.mail_sent_at)}</div>` : ""}</td>
        <td>${i.status === "completed" ? stars(i.rating) : "—"}</td>
        <td><div class="row" style="justify-content:flex-end;gap:.35rem">
          ${["booked", "details_sent"].includes(i.status) ? `<button class="btn sm" data-mail="${i.id}">${i.status === "booked" ? "Send details" : "Resend"}</button>` : ""}
          ${["booked", "details_sent", "completed"].includes(i.status) ? `<button class="btn secondary sm" data-rate="${i.id}">${i.status === "completed" ? "Edit rating" : "Rate & complete"}</button>` : ""}
          ${["booked", "details_sent"].includes(i.status) ? `<button class="btn danger sm" data-cancel="${i.id}">Cancel</button>` : ""}
        </div></td></tr>`).join("")}
      </tbody></table></div>`;
  }

  function wireInterviewActions(root, rows, reload) {
    const find = (id) => rows.find((r) => r.id == id);
    $$("[data-cand]", root).forEach((a) => (a.onclick = (e) => { e.preventDefault(); candidateModal(a.dataset.cand); }));
    $$("[data-mail]", root).forEach((b) => (b.onclick = () => mailModal(find(b.dataset.mail), reload)));
    $$("[data-rate]", root).forEach((b) => (b.onclick = () => rateModal(find(b.dataset.rate), reload)));
    $$("[data-cancel]", root).forEach((b) => (b.onclick = () => {
      if (!confirm("Cancel this interview? The slot is freed and the candidate can re-book without paying again.")) return;
      busy(b, async () => { await api(`/admin/interviews/${b.dataset.cancel}/cancel`, { method: "POST" }); toast("Interview cancelled."); reload(); });
    }));
  }

  function mailModal(iv, reload) {
    const m = openModal("Send interview details", `
      <dl class="kv"><dt>To</dt><dd>${esc(iv.candidate_email || "— (no email on file)")}</dd><dt>Candidate</dt><dd>${esc(iv.candidate_name || iv.username)}</dd>
      <dt>When</dt><dd>${fmtDateTime(iv.start_at)} (${iv.duration_min} min)</dd><dt>Interviewer</dt><dd>${esc(iv.interviewer_name)}</dd>
      <dt>Meeting link</dt><dd>${iv.meeting_link ? esc(iv.meeting_link) : '<span class="badge warn">Not set</span>'}</dd></dl>
      ${iv.meeting_link ? "" : `<div class="field" style="margin-top:1rem"><label>Add meeting link now</label><input id="m-link" type="url" placeholder="https://meet.google.com/..."></div>`}
      <div class="field" style="margin-top:1rem"><label>Extra note for the candidate (optional)</label><textarea id="m-note" rows="3" placeholder="e.g. Please keep your project repo ready to share."></textarea></div>
      <label style="font-weight:500"><input type="checkbox" id="m-cc" ${iv.interviewer_email ? "checked" : "disabled"}> Also send a copy to the interviewer ${iv.interviewer_email ? `(${esc(iv.interviewer_email)})` : "(no email on slot)"}</label>
      <p class="hint">The email includes booking ID, role, date/time (IST), duration, interviewer, meeting link, instructions and a calendar invite (.ics).</p>
      <div class="row" style="justify-content:flex-end;margin-top:1rem"><button class="btn" id="m-send">Send email</button></div>`);
    $("#m-send", m.el).onclick = (e) => busy(e.currentTarget, async () => {
      const link = $("#m-link", m.el)?.value.trim();
      if (link) await api(`/admin/slots/${iv.slot_id}`, { method: "PUT", body: { meeting_link: link } });
      const d = await api(`/admin/interviews/${iv.id}/send-mail`, { body: { note: $("#m-note", m.el).value, cc_interviewer: $("#m-cc", m.el).checked } });
      toast(`Interview details sent to ${d.sent_to}.`, "success");
      m.close(); reload();
    });
  }

  function rateModal(iv, reload) {
    const m = openModal(`Rate interview – ${iv.candidate_name || iv.username}`, `
      <p class="muted small">${esc(iv.booking_ref)} · ${fmtDateTime(iv.start_at)} · ${esc(iv.role || "")}</p>
      <div class="grid-3">
        <div class="field"><label>Overall *</label><div id="r-overall"></div></div>
        <div class="field"><label>Technical</label><div id="r-tech"></div></div>
        <div class="field"><label>Communication</label><div id="r-comm"></div></div>
      </div>
      <div class="field"><label>Feedback for the candidate *</label><textarea id="r-feedback" rows="5" placeholder="Strengths, areas to improve, and suggestions for the next interview.">${esc(iv.feedback || "")}</textarea></div>
      <label style="font-weight:500"><input type="checkbox" id="r-notify" checked> Email the candidate that their result is ready</label>
      <div class="row" style="justify-content:flex-end;margin-top:1rem"><button class="btn" id="r-save">Save &amp; mark completed</button></div>`);
    const overall = StarInput($("#r-overall", m.el), iv.rating || 0);
    const tech = StarInput($("#r-tech", m.el), iv.technical_rating || 0);
    const comm = StarInput($("#r-comm", m.el), iv.communication_rating || 0);
    $("#r-save", m.el).onclick = (e) => {
      if (!overall.value) return toast("Give an overall rating.", "error");
      busy(e.currentTarget, async () => {
        await api(`/admin/interviews/${iv.id}/complete`, { body: {
          rating: overall.value, technical_rating: tech.value || null, communication_rating: comm.value || null,
          feedback: $("#r-feedback", m.el).value, notify: $("#r-notify", m.el).checked } });
        toast("Rating saved. The candidate can now see it in their profile.", "success");
        m.close(); reload();
      });
    };
  }

  /* ================================================================ SLOTS */
  let slotCache = [], slotCal = null, slotDay = null;
  async function loadSlots() {
    try { slotCache = (await api("/admin/slots")).slots; } catch (e) { return toast(e.message, "error"); }
    const byDay = new Set(slotCache.map((s) => dayKey(new Date(s.start_at))));
    if (!slotDay) { slotDay = dayKey(new Date()); $("#s-date").value = slotDay; }
    slotCal = Calendar($("#slot-cal"), { marked: (k) => byDay.has(k), onSelect: (k) => { slotDay = k; $("#s-date").value = k; renderSlotDay(); } });
    slotCal.goTo(slotDay);
    renderSlotDay();
  }

  function renderSlotDay() {
    const list = slotCache.filter((s) => dayKey(new Date(s.start_at)) === slotDay);
    $("#slot-day-title").textContent = "Slots on " + new Date(slotDay + "T00:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    $("#slot-list").innerHTML = list.length ? `<div class="table-wrap"><table><thead><tr><th>Time</th><th>Interviewer</th><th>Meeting link</th><th>Status</th><th></th></tr></thead><tbody>
      ${list.map((s) => `<tr><td>${fmtTime(s.start_at)} · ${s.duration_min} min</td><td>${esc(s.interviewer_name)}<div class="small muted">${esc(s.interviewer_email || "")}</div></td>
      <td class="small">${s.meeting_link ? `<a href="${esc(s.meeting_link)}" target="_blank" rel="noopener">${esc(s.meeting_link)}</a>` : '<span class="muted">—</span>'}</td>
      <td>${s.booked_by ? `<span class="badge warn">Booked</span><div class="small">${esc(s.booked_by.name || s.booked_by.username)}</div>` : new Date(s.start_at) < new Date() ? '<span class="badge">Past</span>' : '<span class="badge ok">Open</span>'}</td>
      <td><div class="row" style="justify-content:flex-end;gap:.35rem"><button class="btn ghost sm" data-link="${s.id}">Edit link</button>${s.booked_by ? "" : `<button class="btn danger sm" data-del="${s.id}">Delete</button>`}</div></td></tr>`).join("")}
      </tbody></table></div>` : `<div class="empty">No slots on this day. Use the form to add some.</div>`;
    $$("[data-del]", $("#slot-list")).forEach((b) => (b.onclick = () => {
      if (!confirm("Delete this slot?")) return;
      busy(b, async () => { await api("/admin/slots/" + b.dataset.del, { method: "DELETE" }); toast("Slot deleted."); loadSlots(); });
    }));
    $$("[data-link]", $("#slot-list")).forEach((b) => (b.onclick = () => {
      const s = slotCache.find((x) => x.id == b.dataset.link);
      const link = prompt("Meeting link", s.meeting_link || "https://");
      if (link === null) return;
      busy(b, async () => { await api("/admin/slots/" + s.id, { method: "PUT", body: { meeting_link: link.trim() === "https://" ? "" : link.trim() } }); toast("Link updated."); loadSlots(); });
    }));
  }

  $("#slot-form").onsubmit = (e) => {
    e.preventDefault();
    const date = $("#s-date").value, time = $("#s-time").value;
    if (!date || !time) return toast("Pick a date and start time.", "error");
    const start = new Date(`${date}T${time}`);
    if (start <= new Date()) return toast("Start time must be in the future.", "error");
    busy($("button[type=submit]", e.target), async () => {
      const d = await api("/admin/slots", { body: {
        start_at: start.toISOString(), duration_min: Number($("#s-dur").value), count: Number($("#s-count").value),
        gap_min: Number($("#s-gap").value), interviewer_name: $("#s-name").value.trim(),
        interviewer_email: $("#s-email").value.trim(), meeting_link: $("#s-link").value.trim() } });
      toast(`${d.created.length} slot(s) created${d.skipped ? `, ${d.skipped} skipped (overlap)` : ""}.`, "success");
      slotDay = date; loadSlots();
    });
  };

  /* ================================================================ CANDIDATES */
  let searchTimer;
  $("#cand-search").addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(loadCandidates, 300); });
  async function loadCandidates() {
    try {
      const q = $("#cand-search").value.trim();
      const d = await api("/admin/users" + (q ? "?q=" + encodeURIComponent(q) : ""));
      $("#cand-table").innerHTML = d.users.length ? `<div class="table-wrap"><table><thead><tr><th>Candidate</th><th>Contact</th><th>Role</th><th>Qualification</th><th>Experience</th><th>Best test</th><th>Interviews</th><th>Best rating</th></tr></thead><tbody>
        ${d.users.map((u) => `<tr><td><a href="#" data-cand="${u.id}">${esc(u.name || "(no name)")}</a><div class="small muted">@${esc(u.username)}</div></td>
        <td class="small">${esc(u.email || "")}<br>${esc(u.phone || "")}</td><td>${esc(u.role || "—")}</td><td>${esc(u.qualification || "—")}</td><td>${esc(u.experience)}</td>
        <td>${u.best_test != null ? `<span class="badge ${u.best_test >= 75 ? "ok" : "bad"}">${u.best_test}%</span>` : "—"}</td><td>${u.interviews}</td><td>${stars(u.best_rating)}</td></tr>`).join("")}
        </tbody></table></div>` : `<div class="empty">No candidates found.</div>`;
      $$("[data-cand]", $("#cand-table")).forEach((a) => (a.onclick = (e) => { e.preventDefault(); candidateModal(a.dataset.cand); }));
    } catch (e) { toast(e.message, "error"); }
  }

  async function candidateModal(uid) {
    let d;
    try { d = await api("/admin/users/" + uid); } catch (e) { return toast(e.message, "error"); }
    const p = d.profile || {};
    const list = (arr) => (arr && arr.length ? arr.map((x) => `<span class="tag">${esc(x)}</span>`).join(" ") : "—");
    const m = openModal(p.name || d.user.username, `
      <dl class="kv">
        <dt>Username</dt><dd>@${esc(d.user.username)}</dd><dt>Email</dt><dd>${esc(p.email || d.user.email || "—")}</dd>
        <dt>Phone</dt><dd>${esc(p.phone || d.user.phone || "—")}</dd><dt>Interview role</dt><dd>${esc(p.target_role || "—")}</dd>
        <dt>Qualification</dt><dd>${esc(p.qualification || "—")}</dd>
        <dt>Experience</dt><dd>${p.is_fresher ? "Fresher" : `${p.experience_years} years`}</dd>
        <dt>GitHub</dt><dd>${p.github_url ? `<a href="${esc(p.github_url)}" target="_blank" rel="noopener">${esc(p.github_url)}</a>` : "—"}</dd>
        <dt>Skills</dt><dd>${list(p.skills)}</dd><dt>Courses</dt><dd>${list(p.courses)}</dd>
        <dt>Resume</dt><dd>${p.has_resume ? `<a href="#" id="c-resume">${esc(p.resume_name)}</a>` : "—"}</dd>
      </dl>
      ${(p.experience || []).length ? `<h3 style="margin-top:1rem">Work experience</h3>${p.experience.map((x) => `<div class="repeat-item"><b>${esc(x.title)}</b> <span class="muted small">${esc(x.duration)}</span><div class="small">${esc(x.description)}</div></div>`).join("")}` : ""}
      ${(p.projects || []).length ? `<h3 style="margin-top:1rem">Projects</h3>${p.projects.map((x) => `<div class="repeat-item"><b>${esc(x.title)}</b> ${x.link ? `<a class="small" href="${esc(x.link)}" target="_blank" rel="noopener">link</a>` : ""}<div class="small">${esc(x.description)}</div></div>`).join("")}` : ""}
      <h3 style="margin-top:1rem">Documents</h3>
      ${d.documents.length ? `<table><tbody>${d.documents.map((x) => `<tr><td>${esc(x.doc_type)}</td><td><a href="#" data-doc="${x.id}">${esc(x.name)}</a></td><td>${fileSize(x.size)}</td></tr>`).join("")}</tbody></table>` : '<p class="muted">None</p>'}
      <h3 style="margin-top:1rem">Qualifying tests</h3>
      ${d.tests.length ? `<table><tbody>${d.tests.map((t) => `<tr><td>${fmtDateTime(t.scheduled_at)}</td><td>${badge(t.status)}</td><td>${t.percent != null ? t.percent + "%" : "—"}</td><td>${esc(t.topics.join(", "))}</td></tr>`).join("")}</tbody></table>` : '<p class="muted">None</p>'}
      <h3 style="margin-top:1rem">Interviews</h3>
      ${d.interviews.length ? `<table><tbody>${d.interviews.map((i) => `<tr><td>#${i.attempt_no}</td><td>${fmtDateTime(i.start_at)}</td><td>${badge(i.status)}</td><td>${stars(i.rating)}</td><td class="small">${esc(i.feedback || "")}</td></tr>`).join("")}</tbody></table>` : '<p class="muted">None</p>'}
    `, { wide: true });
    if ($("#c-resume", m.el)) $("#c-resume", m.el).onclick = (e) => { e.preventDefault(); downloadAuthed(`/admin/users/${uid}/resume`, p.resume_name); };
    $$("[data-doc]", m.el).forEach((a) => (a.onclick = (e) => { e.preventDefault(); const doc = d.documents.find((x) => x.id == a.dataset.doc); downloadAuthed(`/admin/users/${uid}/documents/${doc.id}`, doc.name); }));
  }

  /* ================================================================ PAYMENTS */
  async function loadPayments() {
    try {
      const d = await api("/admin/payments");
      const total = d.payments.filter((p) => p.status === "paid").reduce((a, p) => a + p.amount, 0);
      $("#pay-table").innerHTML = `<p class="muted">Total collected: <b>${rupees(total)}</b></p>` + (d.payments.length ? `<div class="table-wrap"><table><thead><tr><th>Date</th><th>Candidate</th><th>Purpose</th><th>Amount</th><th>Status</th><th>Provider ref</th><th>Used for</th></tr></thead><tbody>
        ${d.payments.map((p) => `<tr><td>${fmtDateTime(p.paid_at || p.created_at)}</td><td>${esc(p.name || p.username)}</td><td>${p.purpose === "retake" ? "Re-interview" : "First interview"}</td>
        <td>${rupees(p.amount)}</td><td>${badge(p.status)}</td><td class="small">${esc(p.provider)}: ${esc(p.provider_payment_id || p.order_id || "")}</td><td>${p.interview_id ? "HR-" + String(p.interview_id).padStart(5, "0") : '<span class="muted">Unused</span>'}</td></tr>`).join("")}
        </tbody></table></div>` : `<div class="empty">No payments yet.</div>`);
    } catch (e) { toast(e.message, "error"); }
  }

  go(location.hash.slice(1) || "overview");
})();
