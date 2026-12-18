/* Candidate portal */
(function () {
  if (!Auth.token) return (location.href = "/");
  if (Auth.user && Auth.user.role === "admin") return (location.href = "/admin.html");

  const S = { meta: null, user: null, profile: null, tests: [], ivStatus: null, interviews: [], payments: [], docs: [] };
  const widgets = {};

  $("#logout").onclick = Auth.logout;
  wirePasswordToggles();

  /* ---------------- navigation ---------------- */
  const views = ["dashboard", "profile", "documents", "test", "interviews", "account"];
  function go(view) {
    if (!views.includes(view)) view = "dashboard";
    $$("#nav button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    $$("main > section").forEach((s) => s.classList.toggle("hidden", s.dataset.section !== view));
    history.replaceState(null, "", "#" + view);
    ({ dashboard: renderDashboard, profile: renderProfile, documents: loadDocs, test: loadTests,
       interviews: loadInterviews, account: renderAccount })[view]();
    window.scrollTo(0, 0);
  }
  $$("#nav button").forEach((b) => (b.onclick = () => go(b.dataset.view)));
  document.addEventListener("click", (e) => {
    const a = e.target.closest("[data-go]");
    if (a) { e.preventDefault(); go(a.dataset.go); }
  });

  /* ---------------- boot ---------------- */
  (async function init() {
    try {
      const [meta, prof] = await Promise.all([api("/meta"), api("/profile")]);
      S.meta = meta; S.user = prof.user; S.profile = prof.profile;
      $("#who").textContent = "@" + S.user.username;
      buildProfileForm();
      $("#doc-type").innerHTML = meta.doc_types.map((t) => `<option>${esc(t)}</option>`).join("");
      await refreshStatus();
      go(location.hash.slice(1) || (S.profile.complete ? "dashboard" : "profile"));
    } catch (e) { toast(e.message, "error"); }
  })();

  async function refreshStatus() {
    const [t, s] = await Promise.all([api("/tests"), api("/interview/status")]);
    S.tests = t.tests; S.ivStatus = s;
  }

  /* ================================================================ DASHBOARD */
  function renderDashboard() {
    const p = S.profile, st = S.ivStatus || {};
    $("#hello").textContent = `Welcome${p.name ? ", " + p.name.split(" ")[0] : ""}`;
    const activeTest = S.tests.find((t) => ["scheduled", "in_progress"].includes(t.status));
    const passed = S.tests.find((t) => t.passed);
    const steps = [
      { t: "Create profile", d: p.complete ? "Done" : "Add your details or upload resume", done: p.complete },
      { t: "Schedule test", d: activeTest ? fmtDateTime(activeTest.scheduled_at) : passed ? "Done" : "Pick your availability", done: !!(activeTest || passed) },
      { t: `Score ${S.meta.pass_percent}%+`, d: passed ? `Scored ${passed.percent}%` : "Qualify for interview", done: !!passed },
      { t: "Book interview", d: st.active_interview ? fmtDateTime(st.active_interview.start_at) : st.completed_count ? "Done" : `Fee ${rupees(st.fee)}`, done: !!(st.active_interview || st.completed_count) },
      { t: "Get rated", d: st.best_rating ? `Best: ${st.best_rating}/5` : "Interviewer feedback", done: !!st.completed_count },
    ];
    const cur = steps.findIndex((s) => !s.done);
    $("#journey").innerHTML = steps.map((s, i) => `<div class="step ${s.done ? "done" : i === cur ? "current" : ""}"><b>${i + 1}. ${esc(s.t)}</b>${esc(s.d)}</div>`).join("");

    $("#dash-cards").innerHTML = `
      <div class="card stat"><div class="num">${passed ? passed.percent + "%" : "—"}</div><div class="lbl">Qualifying score</div></div>
      <div class="card stat"><div class="num">${st.completed_count || 0}</div><div class="lbl">Interviews completed</div></div>
      <div class="card stat"><div class="num">${st.best_rating ? stars(st.best_rating) : "—"}</div><div class="lbl">Best interview rating</div></div>`;

    let next;
    if (!p.complete) next = `<h3>Next: complete your profile</h3><p class="muted">Missing: ${esc(p.missing.join(", "))}. Upload your resume to fill it in automatically.</p><button class="btn" data-go="profile">Go to profile</button>`;
    else if (!passed && !activeTest) next = `<h3>Next: schedule your qualifying test</h3><p class="muted">${S.meta.test_questions} questions · ${S.meta.test_duration} minutes · generated from your role, qualification, experience and skills.</p><button class="btn" data-go="test">Pick a date</button>`;
    else if (activeTest) next = `<h3>Your test is scheduled</h3><p class="muted">${fmtDateTime(activeTest.scheduled_at)} · Topics: ${esc(activeTest.topics.join(", "))}</p><button class="btn" data-go="test">View test</button>`;
    else if (st.active_interview) next = `<h3>Upcoming interview</h3><p class="muted">${fmtDateTime(st.active_interview.start_at)} with ${esc(st.active_interview.interviewer_name)}. ${st.active_interview.mail_sent_at ? "Details have been emailed to you." : "You'll receive the details by email."}</p><button class="btn" data-go="interviews">View interview</button>`;
    else if (st.completed_count) next = `<h3>Want a better rating?</h3><p class="muted">Book another interview for ${rupees(S.meta.retake_fee)}.</p><button class="btn" data-go="interviews">Book again</button>`;
    else next = `<h3>You've qualified! 🎉</h3><p class="muted">Pay ${rupees(st.fee)} and book your interview slot.</p><button class="btn" data-go="interviews">Book interview</button>`;
    $("#dash-next").innerHTML = next;
  }

  /* ================================================================ PROFILE */
  function buildProfileForm() {
    $("#p-role").innerHTML = `<option value="">Select a role</option>` + S.meta.roles.map((r) => `<option>${esc(r)}</option>`).join("");
    $("#qual-list").innerHTML = S.meta.qualifications.map((q) => `<option value="${esc(q)}">`).join("");
    widgets.skills = TagInput($("#p-skills"), [], { placeholder: "e.g. Python, React, SQL", suggestions: ["Python", "Java", "JavaScript", "TypeScript", "React", "Angular", "Node.js", "Express", "Django", "Flask", "Spring Boot", "SQL", "MySQL", "PostgreSQL", "MongoDB", "HTML", "CSS", "Git", "Docker", "Kubernetes", "AWS", "Linux", "Data Structures", "Machine Learning", "Pandas", "Excel", "Power BI", "Tableau", "Selenium", "Manual Testing", "REST API"] });
    widgets.courses = TagInput($("#p-courses"), [], { placeholder: "e.g. AWS Cloud Practitioner" });
    widgets.experience = RepeatList($("#p-experience"), [
      { key: "title", label: "Role & company", placeholder: "Software Engineer, ABC Pvt Ltd" },
      { key: "duration", label: "Duration", placeholder: "Jan 2022 – Present" },
      { key: "description", label: "What you did", type: "textarea" },
    ], [], "Add experience");
    widgets.projects = RepeatList($("#p-projects"), [
      { key: "title", label: "Project title", placeholder: "Online Exam Portal" },
      { key: "link", label: "Link (GitHub / live)", type: "url", placeholder: "https://github.com/..." },
      { key: "description", label: "Description & tech stack", type: "textarea" },
    ], [], "Add project");
    $$("input[name=exp-type]").forEach((r) => (r.onchange = () => $("#exp-block").classList.toggle("hidden", r.value !== "experienced" || !r.checked)));
    $("#profile-form").onsubmit = saveProfile;
    $("#resume-file").onchange = uploadResume;
    $("#resume-download").onclick = () => downloadAuthed("/profile/resume", S.profile.resume_name);
  }

  function renderProfile() {
    const p = S.profile;
    $("#p-name").value = p.name || "";
    if (p.target_role && !S.meta.roles.includes(p.target_role)) $("#p-role").insertAdjacentHTML("beforeend", `<option>${esc(p.target_role)}</option>`);
    $("#p-role").value = p.target_role || "";
    $("#p-email").value = p.email || "";
    $("#p-phone").value = (p.phone || "").replace(/^\+91/, "");
    $("#p-qual").value = p.qualification || "";
    $("#p-github").value = p.github_url || "";
    widgets.skills.set(p.skills);
    widgets.courses.set(p.courses);
    widgets.experience.set(p.experience);
    widgets.projects.set(p.projects);
    const experienced = !p.is_fresher && p.experience_years > 0;
    $(`input[name=exp-type][value=${experienced ? "experienced" : "fresher"}]`).checked = true;
    $("#exp-block").classList.toggle("hidden", !experienced);
    $("#p-years").value = experienced ? p.experience_years : "";
    $("#resume-name").textContent = p.has_resume ? `Current resume: ${p.resume_name}` : "";
    $("#resume-download").classList.toggle("hidden", !p.has_resume);
    $("#profile-missing").innerHTML = p.complete ? "" : `<div class="notice warn">Complete these to schedule your qualifying test: <b>${esc(p.missing.join(", "))}</b></div>`;
  }

  function collectProfile() {
    const experienced = $("input[name=exp-type]:checked")?.value === "experienced";
    return {
      name: $("#p-name").value.trim(), target_role: $("#p-role").value, email: $("#p-email").value.trim(),
      phone: $("#p-phone").value.trim(), qualification: $("#p-qual").value.trim(), github_url: $("#p-github").value.trim(),
      skills: widgets.skills.values, courses: widgets.courses.values, projects: widgets.projects.values,
      experience: experienced ? widgets.experience.values : widgets.experience.values,
      is_fresher: !experienced, experience_years: experienced ? Number($("#p-years").value || 0) : 0,
    };
  }

  function saveProfile(e) {
    e.preventDefault();
    const data = collectProfile();
    if (!data.name) return toast("Enter your full name.", "error");
    if (!data.is_fresher && !(data.experience_years > 0)) return toast("Enter your years of experience, or choose Fresher.", "error");
    busy($("button[type=submit]", e.target), async () => {
      const d = await api("/profile", { method: "PUT", body: data });
      S.profile = d.profile;
      renderProfile();
      await refreshStatus();
      toast(d.profile.complete ? "Profile saved. You can now schedule your qualifying test." : "Profile saved.", "success");
    });
  }

  async function uploadResume(e) {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    if (file.size > 10 * 1024 * 1024) return toast("File is too large (max 10 MB).", "error");
    const fd = new FormData(); fd.append("file", file);
    const label = $("#resume-file").parentElement;
    label.style.opacity = ".6"; label.firstChild.textContent = "Reading resume…";
    try {
      const d = await api("/profile/resume", { body: fd });
      S.profile = d.profile;
      renderProfile();
      const found = ["name", "email", "phone", "qualification", "target_role", "github_url"].filter((k) => d.parsed[k]).length;
      toast(`Profile created from your resume (${found} fields, ${d.parsed.skills.length} skills, ${d.parsed.projects.length} projects). Review and save.`, "success");
    } catch (er) { toast(er.message, "error"); }
    finally { label.style.opacity = ""; label.firstChild.textContent = "Upload resume"; }
  }

  /* ================================================================ DOCUMENTS */
  async function loadDocs() {
    try { S.docs = (await api("/documents")).documents; } catch (e) { return toast(e.message, "error"); }
    $("#doc-list").innerHTML = S.docs.length ? `<div class="table-wrap"><table><thead><tr><th>Type</th><th>File</th><th>Size</th><th>Uploaded</th><th></th></tr></thead><tbody>
      ${S.docs.map((d) => `<tr><td>${esc(d.doc_type)}</td><td>${esc(d.name)}</td><td>${fileSize(d.size)}</td><td>${fmtDate(d.uploaded_at)}</td>
      <td class="row" style="justify-content:flex-end"><button class="btn ghost sm" data-dl="${d.id}">Download</button><button class="btn danger sm" data-del="${d.id}">Delete</button></td></tr>`).join("")}
      </tbody></table></div>` : `<div class="empty">No documents yet.</div>`;
    $$("[data-dl]").forEach((b) => (b.onclick = () => { const d = S.docs.find((x) => x.id == b.dataset.dl); downloadAuthed("/documents/" + d.id, d.name); }));
    $$("[data-del]").forEach((b) => (b.onclick = () => {
      if (!confirm("Delete this document?")) return;
      busy(b, async () => { await api("/documents/" + b.dataset.del, { method: "DELETE" }); toast("Deleted."); loadDocs(); });
    }));
  }
  $("#doc-form").onsubmit = (e) => {
    e.preventDefault();
    const file = $("#doc-file").files[0];
    if (!file) return toast("Choose a file.", "error");
    if (file.size > 10 * 1024 * 1024) return toast("File is too large (max 10 MB).", "error");
    const fd = new FormData(); fd.append("file", file); fd.append("doc_type", $("#doc-type").value);
    busy($("button[type=submit]", e.target), async () => {
      await api("/documents", { body: fd });
      $("#doc-file").value = ""; toast("Uploaded.", "success"); loadDocs();
    });
  };

  /* ================================================================ QUALIFYING TEST */
  let countdownTimer;
  async function loadTests() {
    try { await refreshStatus(); } catch (e) { return toast(e.message, "error"); }
    renderTests();
  }

  function renderTests() {
    clearInterval(countdownTimer);
    const main = $("#test-main");
    const p = S.profile, m = S.meta;
    const passed = S.tests.find((t) => t.passed);
    const active = S.tests.find((t) => ["scheduled", "in_progress"].includes(t.status));

    if (!p.complete) {
      main.innerHTML = `<div class="card"><h2>Qualifying test</h2><div class="notice warn">Complete your profile first. Missing: <b>${esc(p.missing.join(", "))}</b></div><button class="btn" data-go="profile">Complete profile</button></div>`;
    } else if (passed) {
      main.innerHTML = `<div class="card"><h2>You've qualified 🎉</h2><div class="notice ok">You scored <b>${passed.percent}%</b> (${passed.score}/${passed.total}) on ${fmtDate(passed.submitted_at)}. Pass mark: ${m.pass_percent}%.</div>
        ${breakdownHtml(passed)}<button class="btn" data-go="interviews">Book your interview</button></div>`;
    } else if (active) {
      main.innerHTML = `<div class="card"><h2>Your qualifying test</h2>
        <dl class="kv"><dt>Scheduled for</dt><dd>${fmtDateTime(active.scheduled_at)}</dd>
        <dt>Role</dt><dd>${esc(active.role || "-")}</dd><dt>Topics</dt><dd>${esc(active.topics.join(", "))}</dd>
        <dt>Questions</dt><dd>${active.question_count} multiple choice</dd><dt>Duration</dt><dd>${active.duration_min} minutes</dd>
        <dt>Pass mark</dt><dd>${m.pass_percent}%</dd></dl>
        <div class="notice" id="test-countdown" style="margin-top:1rem"></div>
        <div class="row"><button class="btn" id="start-test">${active.status === "in_progress" ? "Resume test" : "Start test"}</button>
        ${active.status === "scheduled" ? '<button class="btn secondary" id="resched-test">Reschedule</button>' : ""}</div></div>`;
      const startBtn = $("#start-test");
      const tick = () => {
        const opens = new Date(active.scheduled_at).getTime(), closes = opens + m.test_window * 60000, now = Date.now();
        const cd = $("#test-countdown");
        if (!cd) return clearInterval(countdownTimer);
        if (active.status === "in_progress") { cd.textContent = "Your test is in progress. Resume now – the timer is running."; startBtn.disabled = false; }
        else if (now < opens) {
          const s = Math.floor((opens - now) / 1000);
          const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), mi = Math.floor((s % 3600) / 60), se = s % 60;
          cd.textContent = `Test opens in ${d ? d + "d " : ""}${h}h ${mi}m ${se}s. The paper has already been generated for your profile.`;
          startBtn.disabled = true;
        } else if (now <= closes) { cd.textContent = `Your test is open now. Start before ${fmtTime(new Date(closes).toISOString())}.`; startBtn.disabled = false; cd.className = "notice ok"; }
        else { cd.textContent = "You missed this test window. Please reschedule."; cd.className = "notice bad"; startBtn.disabled = true; }
      };
      tick(); countdownTimer = setInterval(tick, 1000);
      startBtn.onclick = () => busy(startBtn, () => startTest(active.id));
      if ($("#resched-test")) $("#resched-test").onclick = () => availabilityModal(active.id);
    } else {
      const last = S.tests[0];
      main.innerHTML = `<div class="card"><h2>Schedule your qualifying test</h2>
        <p class="muted">Pick when you're available. A ${m.test_questions}-question, ${m.test_duration}-minute test is generated automatically from your role
        (<b>${esc(p.target_role)}</b>), qualification, experience (${p.is_fresher ? "Fresher" : p.experience_years + " yrs"}) and skills. Score ${m.pass_percent}% or more to unlock interviews.</p>
        ${last && last.status === "submitted" ? `<div class="notice warn">Last attempt: ${last.percent}% – you need ${m.pass_percent}%. Review your weak topics and try again.</div>` : ""}
        ${last && last.status === "expired" ? `<div class="notice bad">You missed your last test window. Pick a new time.</div>` : ""}
        <div id="avail-picker"></div></div>`;
      availabilityPicker($("#avail-picker"), async (iso, btn) => {
        await busy(btn, async () => {
          await api("/tests/schedule", { body: { scheduled_at: iso } });
          toast("Test scheduled. Your paper is ready.", "success");
          await loadTests();
        });
      });
    }

    $("#test-history").innerHTML = S.tests.length ? `<div class="table-wrap"><table><thead><tr><th>Scheduled</th><th>Role</th><th>Status</th><th>Score</th><th>Result</th></tr></thead><tbody>
      ${S.tests.map((t) => `<tr><td>${fmtDateTime(t.scheduled_at)}</td><td>${esc(t.role || "-")}</td><td>${badge(t.status)}</td>
      <td>${t.percent != null ? `${t.percent}% (${t.score}/${t.total})` : "—"}</td>
      <td>${t.status === "submitted" ? (t.passed ? '<span class="badge ok">Qualified</span>' : '<span class="badge bad">Not qualified</span>') : "—"}</td></tr>`).join("")}
      </tbody></table></div>` : `<div class="empty">No tests yet.</div>`;
  }

  function breakdownHtml(t) {
    const rows = Object.entries(t.breakdown || {});
    if (!rows.length) return "";
    return `<div class="table-wrap" style="margin:1rem 0"><table><thead><tr><th>Topic</th><th>Correct</th></tr></thead><tbody>
      ${rows.map(([k, v]) => `<tr><td>${esc(k)}</td><td>${v.correct}/${v.total}</td></tr>`).join("")}</tbody></table></div>`;
  }

  /* Calendar + time grid for picking availability. onPick(isoString, button) */
  function availabilityPicker(el, onPick) {
    el.innerHTML = `<div class="grid-2"><div><label>1. Choose a date</label><div id="ap-cal"></div></div>
      <div><label>2. Choose a time</label><div id="ap-times" class="time-grid"><span class="muted small">Select a date first.</span></div>
      <div style="margin-top:1rem"><button class="btn" id="ap-confirm" disabled>Confirm availability</button></div>
      <p class="hint" id="ap-chosen"></p></div></div>`;
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const max = new Date(); max.setDate(max.getDate() + 60);
    let chosen = null;
    Calendar($("#ap-cal", el), {
      minDate: today, maxDate: max,
      onSelect(key) {
        const [y, mo, d] = key.split("-").map(Number);
        const slots = [];
        for (let h = 9; h <= 20; h++) for (const mi of [0, 30]) {
          const dt = new Date(y, mo - 1, d, h, mi);
          if (dt.getTime() > Date.now() + 5 * 60000) slots.push(dt);
        }
        chosen = null; $("#ap-confirm", el).disabled = true; $("#ap-chosen", el).textContent = "";
        $("#ap-times", el).innerHTML = slots.length
          ? slots.map((dt) => `<button type="button" class="time-btn" data-iso="${dt.toISOString()}">${fmtTime(dt.toISOString())}</button>`).join("")
          : `<span class="muted small">No times left on this day. Pick another date.</span>`;
        $$(".time-btn", el).forEach((b) => (b.onclick = () => {
          $$(".time-btn", el).forEach((x) => x.classList.remove("selected"));
          b.classList.add("selected"); chosen = b.dataset.iso;
          $("#ap-confirm", el).disabled = false;
          $("#ap-chosen", el).textContent = "Selected: " + fmtDateTime(chosen);
        }));
      },
    });
    $("#ap-confirm", el).onclick = (e) => chosen && onPick(chosen, e.currentTarget);
  }

  function availabilityModal(testId) {
    const m = openModal("Reschedule test", `<div id="resched-picker"></div>`, { wide: true });
    availabilityPicker($("#resched-picker", m.el), async (iso, btn) => {
      await busy(btn, async () => {
        await api("/tests/" + testId, { method: "PUT", body: { scheduled_at: iso } });
        m.close(); toast("Rescheduled. A fresh paper has been generated.", "success"); loadTests();
      });
    });
  }

  /* ---------- test runner ---------- */
  let runnerTimer, saveTimer;
  async function startTest(id) {
    const d = await api(`/tests/${id}/start`, { method: "POST" });
    const answers = { ...(d.answers || {}) };
    const skew = Date.now() - new Date(d.server_now).getTime();
    const endsAt = new Date(d.ends_at).getTime() + skew;
    const qs = d.questions;
    let submitted = false;

    $("#runner-title").textContent = `Qualifying test – ${d.test.role || ""}`;
    $("#runner-body").innerHTML = `<div class="notice">Answer all ${qs.length} questions. Your answers are saved automatically. The test submits itself when time runs out.</div>` +
      qs.map((q, i) => `<div class="q-card" data-q="${esc(q.id)}"><div class="q-meta">Question ${i + 1} of ${qs.length} · ${esc(q.topic)}</div>
        <div><b>${esc(q.question)}</b></div>
        ${q.options.map((o, oi) => `<label class="opt ${answers[q.id] === oi ? "checked" : ""}"><input type="radio" name="q-${esc(q.id)}" value="${oi}" ${answers[q.id] === oi ? "checked" : ""}> <span>${esc(o)}</span></label>`).join("")}
      </div>`).join("") + `<div class="row" style="justify-content:center"><button class="btn" id="runner-submit-bottom">Submit test</button></div>`;
    $("#runner").classList.remove("hidden");
    document.body.style.overflow = "hidden";

    const progress = () => ($("#runner-progress").textContent = `${Object.keys(answers).length} of ${qs.length} answered`);
    progress();
    $$("#runner-body .q-card").forEach((card) => {
      $$("input", card).forEach((inp) => (inp.onchange = () => {
        answers[card.dataset.q] = Number(inp.value);
        $$(".opt", card).forEach((o) => o.classList.toggle("checked", $("input", o).checked));
        progress();
        clearTimeout(saveTimer);
        saveTimer = setTimeout(() => api(`/tests/${id}/save`, { body: { answers } }).catch(() => {}), 800);
      }));
    });

    const finish = async (auto) => {
      if (submitted) return;
      const unanswered = qs.length - Object.keys(answers).length;
      if (!auto && !confirm(unanswered ? `You have ${unanswered} unanswered question(s). Submit anyway?` : "Submit your test?")) return;
      submitted = true;
      clearInterval(runnerTimer); clearTimeout(saveTimer);
      try {
        const r = await api(`/tests/${id}/submit`, { body: { answers } });
        showResult(r.test);
      } catch (e) { submitted = false; toast(e.message, "error"); }
    };
    $("#runner-submit").onclick = () => finish(false);
    $("#runner-submit-bottom").onclick = () => finish(false);

    const tick = () => {
      const left = Math.max(0, Math.floor((endsAt - Date.now()) / 1000));
      $("#runner-timer").textContent = `${String(Math.floor(left / 60)).padStart(2, "0")}:${String(left % 60).padStart(2, "0")}`;
      $("#runner-timer").classList.toggle("low", left <= 120);
      if (left <= 0) { toast("Time's up – submitting your test."); finish(true); }
    };
    tick(); runnerTimer = setInterval(tick, 1000);
  }

  function showResult(t) {
    const pass = t.passed;
    $("#runner-timer").textContent = "";
    $("#runner-submit").classList.add("hidden");
    $("#runner-body").innerHTML = `<div class="card" style="text-align:center">
      <h1>${pass ? "Congratulations! 🎉" : "Not quite there yet"}</h1>
      <p style="font-size:2.4rem;font-weight:800;margin:.5rem 0">${t.percent}%</p>
      <p class="muted">${t.score} of ${t.total} correct · pass mark ${S.meta.pass_percent}%</p>
      <div class="notice ${pass ? "ok" : "warn"}">${pass ? `You've qualified for an interview. Your first interview costs ${rupees(S.meta.first_fee)}.` : "You can schedule another attempt. Focus on the topics below."}</div>
      ${breakdownHtml(t)}
      <button class="btn" id="runner-close">${pass ? "Book interview" : "Back to tests"}</button></div>`;
    $("#runner-close").onclick = async () => {
      $("#runner").classList.add("hidden"); $("#runner-submit").classList.remove("hidden");
      document.body.style.overflow = "";
      await refreshStatus();
      go(pass ? "interviews" : "test");
    };
  }

  /* ================================================================ INTERVIEWS */
  async function loadInterviews() {
    try {
      const [s, iv, pay, slots] = await Promise.all([api("/interview/status"), api("/interviews"), api("/payments"), api("/slots")]);
      S.ivStatus = s; S.interviews = iv.interviews; S.payments = pay.payments; S.slots = slots.slots;
    } catch (e) { return toast(e.message, "error"); }
    renderInterviews();
  }

  function renderInterviews() {
    const st = S.ivStatus, main = $("#iv-main");
    if (!st.eligible) {
      main.innerHTML = `<div class="card"><h2>Interviews</h2><div class="notice warn">Score at least ${st.pass_percent}% in the qualifying test to unlock interview booking.</div><button class="btn" data-go="test">Go to qualifying test</button></div>`;
    } else if (st.active_interview) {
      const a = st.active_interview;
      main.innerHTML = `<div class="card"><h2>Your upcoming interview</h2>
        <dl class="kv"><dt>Booking ID</dt><dd>${esc(a.booking_ref)}</dd><dt>Date &amp; time</dt><dd>${fmtDateTime(a.start_at)}</dd>
        <dt>Duration</dt><dd>${a.duration_min} minutes</dd><dt>Interviewer</dt><dd>${esc(a.interviewer_name)}</dd>
        <dt>Attempt</dt><dd>#${a.attempt_no}</dd><dt>Status</dt><dd>${badge(a.status)}</dd>
        ${a.meeting_link ? `<dt>Meeting link</dt><dd><a href="${esc(a.meeting_link)}" target="_blank" rel="noopener">${esc(a.meeting_link)}</a></dd>` : ""}</dl>
        <div class="notice" style="margin-top:1rem">${a.mail_sent_at ? `Interview details were emailed to you on ${fmtDateTime(a.mail_sent_at)}.` : "Our team will email you the meeting details shortly."}</div></div>`;
    } else {
      const paid = st.paid_payment;
      const retake = st.purpose === "retake";
      main.innerHTML = `<div class="card"><h2>${st.completed_count ? "Book another interview for a better rating" : "Book your interview"}</h2>
        <p class="muted">${st.completed_count ? `Each additional interview costs ${rupees(S.meta.retake_fee)}. Your best rating is shown on your profile.` : `You qualified with ${st.passed_percent}%. The first interview costs ${rupees(S.meta.first_fee)}; each later interview for a better rating costs ${rupees(S.meta.retake_fee)}.`}</p>
        <div class="card" style="background:#fbfbfc">
          <div class="row spread"><div><b>Step 1 · Pay interview fee</b><div class="muted small">${retake ? "Re-interview" : "First interview"} fee</div></div>
          ${paid ? `<span class="badge ok">Paid ${rupees(paid.amount)}</span>` : `<button class="btn" id="pay-btn">Pay ${rupees(st.fee)}</button>`}</div>
          ${st.mock_payments && !paid ? '<p class="hint" style="margin-top:.5rem">Demo mode: payments are simulated (no Razorpay keys configured).</p>' : ""}
        </div>
        <div class="card" style="background:#fbfbfc;${paid ? "" : "opacity:.55;pointer-events:none"}">
          <b>Step 2 · Pick an interview slot</b>
          ${S.slots.length ? `<div class="grid-2" style="margin-top:.75rem"><div id="slot-cal"></div><div><div id="slot-times" class="time-grid"><span class="muted small">Dates with available slots are highlighted.</span></div>
            <div style="margin-top:1rem"><button class="btn" id="book-btn" disabled>Book this slot</button></div><p class="hint" id="slot-chosen"></p></div></div>`
            : `<div class="notice warn" style="margin-top:.75rem">No interview slots are open right now. Please check back soon.</div>`}
        </div></div>`;
      if ($("#pay-btn")) $("#pay-btn").onclick = (e) => payFee(e.currentTarget);
      if (S.slots.length) slotPicker();
    }

    $("#iv-history").innerHTML = S.interviews.length ? `<div class="table-wrap"><table><thead><tr><th>#</th><th>Date</th><th>Interviewer</th><th>Status</th><th>Rating</th><th>Feedback</th></tr></thead><tbody>
      ${S.interviews.map((i) => `<tr><td>${i.attempt_no}</td><td>${fmtDateTime(i.start_at)}</td><td>${esc(i.interviewer_name)}</td><td>${badge(i.status)}</td>
      <td>${i.status === "completed" ? `${stars(i.rating)}<div class="small muted">Tech ${i.technical_rating ?? "-"}/5 · Comm ${i.communication_rating ?? "-"}/5</div>` : "—"}</td>
      <td style="max-width:320px">${i.status === "completed" ? esc(i.feedback) : "—"}</td></tr>`).join("")}
      </tbody></table></div>` : `<div class="empty">No interviews yet.</div>`;

    $("#pay-history").innerHTML = S.payments.length ? `<div class="table-wrap"><table><thead><tr><th>Date</th><th>Purpose</th><th>Amount</th><th>Status</th><th>Reference</th></tr></thead><tbody>
      ${S.payments.map((p) => `<tr><td>${fmtDateTime(p.paid_at || p.created_at)}</td><td>${p.purpose === "retake" ? "Re-interview" : "First interview"}</td><td>${rupees(p.amount)}</td><td>${badge(p.status)}</td><td class="small">${esc(p.provider_payment_id || p.order_id || "")}</td></tr>`).join("")}
      </tbody></table></div>` : `<div class="empty">No payments yet.</div>`;
  }

  function slotPicker() {
    const byDay = {};
    S.slots.forEach((s) => { (byDay[dayKey(new Date(s.start_at))] ||= []).push(s); });
    let chosen = null;
    const cal = Calendar($("#slot-cal"), {
      marked: (k) => !!byDay[k],
      minDate: new Date(new Date().setHours(0, 0, 0, 0)),
      onSelect(k) {
        chosen = null; $("#book-btn").disabled = true; $("#slot-chosen").textContent = "";
        const list = byDay[k] || [];
        $("#slot-times").innerHTML = list.length
          ? list.map((s) => `<button type="button" class="time-btn" data-slot="${s.id}" title="${esc(s.interviewer_name)}">${fmtTime(s.start_at)}</button>`).join("")
          : `<span class="muted small">No slots on this day.</span>`;
        $$("#slot-times .time-btn").forEach((b) => (b.onclick = () => {
          $$("#slot-times .time-btn").forEach((x) => x.classList.remove("selected"));
          b.classList.add("selected");
          chosen = S.slots.find((s) => s.id == b.dataset.slot);
          $("#book-btn").disabled = false;
          $("#slot-chosen").textContent = `${fmtDateTime(chosen.start_at)} · ${chosen.duration_min} min · ${chosen.interviewer_name}`;
        }));
      },
    });
    const firstDay = Object.keys(byDay).sort()[0];
    if (firstDay) { cal.goTo(firstDay); $(`[data-day="${firstDay}"]`, $("#slot-cal")).click(); }
    $("#book-btn").onclick = (e) => busy(e.currentTarget, async () => {
      if (!chosen) return;
      await api("/interviews/book", { body: { slot_id: chosen.id } });
      toast("Interview booked! You'll receive the details by email.", "success");
      await refreshStatus(); loadInterviews();
    });
  }

  async function payFee(btn) {
    await busy(btn, async () => {
      const o = await api("/payments/order", { method: "POST" });
      if (o.already_paid) { toast("Payment already received."); return loadInterviews(); }
      if (o.mock) {
        if (!confirm(`Demo payment\n\nSimulate paying ${rupees(o.amount)} for your ${o.purpose === "retake" ? "re-interview" : "first interview"}?`)) return;
        await api("/payments/verify", { body: { payment_id: o.payment_id } });
        toast(`Payment of ${rupees(o.amount)} received.`, "success");
        return loadInterviews();
      }
      await loadScript("https://checkout.razorpay.com/v1/checkout.js");
      await new Promise((resolve) => {
        const rz = new window.Razorpay({
          key: o.key_id, amount: o.amount * 100, currency: "INR", name: S.meta.app_name,
          description: o.purpose === "retake" ? "Re-interview fee" : "First interview fee",
          order_id: o.order_id, prefill: o.prefill, theme: { color: "#0a66c2" },
          handler: async (resp) => {
            try {
              await api("/payments/verify", { body: { payment_id: o.payment_id, ...resp } });
              toast(`Payment of ${rupees(o.amount)} received.`, "success");
              await loadInterviews();
            } catch (e) { toast(e.message, "error"); }
            resolve();
          },
          modal: { ondismiss: resolve },
        });
        rz.on("payment.failed", (r) => toast(r.error?.description || "Payment failed.", "error"));
        rz.open();
      });
    });
  }

  /* ================================================================ ACCOUNT */
  function renderAccount() {
    const u = S.user;
    $("#account-kv").innerHTML = `<dt>Username</dt><dd>@${esc(u.username)}</dd><dt>Sign-in email</dt><dd>${esc(u.email || "—")}</dd>
      <dt>Sign-in phone</dt><dd>${esc(u.phone || "—")}</dd><dt>Member since</dt><dd>${fmtDate(u.created_at)}</dd>`;
  }
  $("#pw-form").onsubmit = (e) => {
    e.preventDefault();
    if ($("#pw-new").value !== $("#pw-new2").value) return toast("Passwords don't match.", "error");
    busy($("button[type=submit]", e.target), async () => {
      const d = await api("/auth/change-password", { body: { current_password: $("#pw-cur").value, new_password: $("#pw-new").value } });
      Auth.save(d.token, S.user);
      e.target.reset(); toast("Password changed. Other devices have been signed out.", "success");
    });
  };
})();
