const loginForm = document.getElementById("loginForm");
if (loginForm) {
  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const errorBox = document.getElementById("error");
    errorBox.textContent = "";
    try {
      const response = await fetch("/api/login", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        credentials: "same-origin",
        body: JSON.stringify({
          email: document.getElementById("email").value,
          password: document.getElementById("password").value
        })
      });
      window.location.href = response.ok ? "/welcome.html" : "/auth-failed.html";
    } catch (error) {
      errorBox.textContent = "Unable to contact authentication service.";
    }
  });
}
const studentName = document.getElementById("studentName");
if (studentName) {
  fetch("/api/me", {credentials: "same-origin"})
    .then(async response => {
      if (!response.ok) { window.location.href = "/"; return null; }
      return response.json();
    })
    .then(data => { if (data) studentName.textContent = data.name; })
    .catch(() => window.location.href = "/");
}
const logoutButton = document.getElementById("logoutButton");
if (logoutButton) {
  logoutButton.addEventListener("click", async () => {
    await fetch("/api/logout", {method: "POST", credentials: "same-origin"});
    window.location.href = "/";
  });
}
