/* Sign in / Join (email-or-mobile + OTP + username/password) / Forgot password */
(function () {
  const goHome = (user) => (location.href = user.role === "admin" ? "/admin.html" : "/user.html");
  if (Auth.token && Auth.user) {
    api("/auth/me", { noRedirect: true }).then((d) => goHome(d.user)).catch(() => Auth.clear());
  }
  wirePasswordToggles();

  const COMMON = ["123456", "12345678", "password", "qwerty", "111111", "abc123", "password1", "123456789", "iloveyou", "admin", "welcome", "letmein"];
  const sections = { login: $("#tab-login"), join: $("#tab-join"), forgot: $("#tab-forgot") };

  function show(name) {
    Object.entries(sections).forEach(([k, el]) => el.classList.toggle("hidden", k !== name));
    $$(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    $(".tabs").classList.toggle("hidden", name === "forgot");
  }
  $$(".tabs button").forEach((b) => (b.onclick = () => show(b.dataset.tab)));
  $("#forgot-link").onclick = (e) => { e.preventDefault(); $("#forgot-id").value = $("#login-id").value.includes("@") ? $("#login-id").value : ""; show("forgot"); };
  $$(".back-login").forEach((a) => (a.onclick = (e) => { e.preventDefault(); resetForgot(); show("login"); }));
  if (location.hash === "#join") show("join");

  function showDevOtp(el, data) {
    if (data.dev_otp) { el.textContent = `DEV MODE – your code is ${data.dev_otp}`; el.classList.remove("hidden"); }
    else el.classList.add("hidden");
  }

  function cooldown(link, seconds = 60) {
    const label = link.textContent;
    link.style.pointerEvents = "none"; link.style.opacity = ".5";
    let n = seconds;
    const t = setInterval(() => {
      link.textContent = `Resend in ${--n}s`;
      if (n <= 0) { clearInterval(t); link.textContent = label; link.style.pointerEvents = ""; link.style.opacity = ""; }
    }, 1000);
  }

  /* ---------- Sign in ---------- */
  $("#login-form").onsubmit = (e) => {
    e.preventDefault();
    const btn = $("button[type=submit]", e.target);
    busy(btn, async () => {
      const d = await api("/auth/login", { body: { identifier: $("#login-id").value.trim(), password: $("#login-pw").value }, noRedirect: true });
      Auth.save(d.token, d.user);
      goHome(d.user);
    });
  };

  /* ---------- Join ---------- */
  let joinIdentifier = "";
  const sendJoinCode = async () => {
    const d = await api("/auth/register/start", { body: { identifier: joinIdentifier }, noRedirect: true });
    $("#join-sent-msg").textContent = d.message;
    showDevOtp($("#join-dev-otp"), d);
    cooldown($("#join-resend"));
  };
  $("#join-step1").onsubmit = (e) => {
    e.preventDefault();
    joinIdentifier = $("#join-id").value.trim();
    if (!joinIdentifier) return toast("Enter your email or mobile number.", "error");
    busy($("button[type=submit]", e.target), async () => {
      await sendJoinCode();
      $("#join-step1").classList.add("hidden");
      $("#join-step2").classList.remove("hidden");
      $("#join-otp").focus();
    });
  };
  $("#join-resend").onclick = (e) => { e.preventDefault(); sendJoinCode().catch((er) => toast(er.message, "error")); };
  $("#join-change").onclick = (e) => {
    e.preventDefault();
    $("#join-step2").classList.add("hidden"); $("#join-step1").classList.remove("hidden");
  };

  const USERNAME_RE = /^[A-Za-z][A-Za-z0-9_-]{2,29}$/;
  let usernameTimer;
  $("#join-username").addEventListener("input", () => {
    clearTimeout(usernameTimer);
    const u = $("#join-username").value.trim();
    const hint = $("#username-hint");
    updateRules();
    if (!u) { hint.textContent = "3–30 characters; start with a letter; letters, numbers, _ and - only."; hint.style.color = ""; return; }
    if (!USERNAME_RE.test(u)) { hint.textContent = "3–30 characters; start with a letter; letters, numbers, _ and - only."; hint.style.color = "var(--bad)"; return; }
    usernameTimer = setTimeout(async () => {
      try {
        const d = await api("/auth/username-available?username=" + encodeURIComponent(u), { noRedirect: true });
        hint.textContent = d.available ? "✓ Username is available" : (d.reason || "That username is taken.");
        hint.style.color = d.available ? "var(--ok)" : "var(--bad)";
      } catch { /* ignore */ }
    }, 350);
  });

  function updateRules() {
    const pw = $("#join-pw").value, u = $("#join-username").value.trim().toLowerCase();
    const rules = {
      len: pw.length >= 6 && pw.length <= 128,
      user: pw.length > 0 && !(u.length >= 3 && pw.toLowerCase().includes(u)),
      common: pw.length > 0 && !COMMON.includes(pw.toLowerCase()),
    };
    Object.entries(rules).forEach(([k, ok]) => $(`#join-rules [data-rule="${k}"]`).classList.toggle("ok", ok));
    return Object.values(rules).every(Boolean);
  }
  $("#join-pw").addEventListener("input", updateRules);

  $("#join-step2").onsubmit = (e) => {
    e.preventDefault();
    const otp = $("#join-otp").value.trim();
    if (!/^\d{6}$/.test(otp)) return toast("Enter the 6-digit code.", "error");
    if (!USERNAME_RE.test($("#join-username").value.trim())) return toast("Choose a valid username.", "error");
    if (!updateRules()) return toast("Your password doesn't meet the rules yet.", "error");
    busy($("button[type=submit]", e.target), async () => {
      const d = await api("/auth/register/complete", {
        body: { identifier: joinIdentifier, otp, username: $("#join-username").value.trim(), password: $("#join-pw").value },
        noRedirect: true,
      });
      Auth.save(d.token, d.user);
      location.href = "/user.html#profile";
    });
  };

  /* ---------- Forgot password ---------- */
  let forgotIdentifier = "";
  function resetForgot() {
    $("#forgot-step1").classList.remove("hidden"); $("#forgot-step2").classList.add("hidden");
    $("#forgot-otp").value = $("#forgot-pw").value = $("#forgot-pw2").value = "";
  }
  const sendForgotCode = async () => {
    const d = await api("/auth/forgot/start", { body: { identifier: forgotIdentifier }, noRedirect: true });
    $("#forgot-sent-msg").textContent = d.message;
    showDevOtp($("#forgot-dev-otp"), d);
    cooldown($("#forgot-resend"));
  };
  $("#forgot-step1").onsubmit = (e) => {
    e.preventDefault();
    forgotIdentifier = $("#forgot-id").value.trim();
    if (!forgotIdentifier) return toast("Enter your email or phone.", "error");
    busy($("button[type=submit]", e.target), async () => {
      await sendForgotCode();
      $("#forgot-step1").classList.add("hidden"); $("#forgot-step2").classList.remove("hidden");
      $("#forgot-otp").focus();
    });
  };
  $("#forgot-resend").onclick = (e) => { e.preventDefault(); sendForgotCode().catch((er) => toast(er.message, "error")); };
  $("#forgot-step2").onsubmit = (e) => {
    e.preventDefault();
    const pw = $("#forgot-pw").value;
    if (pw.length < 6) return toast("Password must be 6 characters or more.", "error");
    if (pw !== $("#forgot-pw2").value) return toast("Passwords don't match.", "error");
    busy($("button[type=submit]", e.target), async () => {
      const d = await api("/auth/forgot/reset", { body: { identifier: forgotIdentifier, otp: $("#forgot-otp").value.trim(), new_password: pw }, noRedirect: true });
      toast(d.message, "success");
      resetForgot(); show("login");
      $("#login-pw").value = ""; $("#login-pw").focus();
    });
  };
})();
