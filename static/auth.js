"use strict";
const get = id => document.getElementById(id);
let registering = false;
function switchMode(value) {
  registering = value;
  get("login-tab").setAttribute("aria-pressed", String(!value));
  get("register-tab").setAttribute("aria-pressed", String(value));
  for (const id of ["login-help", "password-help", "repeat"]) get(id).hidden = !value;
  get("confirmation").required = value;
  get("confirmation").value = "";
  get("password").value = "";
  get("password").autocomplete = value ? "new-password" : "current-password";
  get("submit-account").textContent = value ? "Создать аккаунт" : "Войти";
  get("error").hidden = true;
  get("login").focus();
}
get("login-tab").onclick = () => switchMode(false);
get("register-tab").onclick = () => switchMode(true);
get("account-form").addEventListener("submit", async event => {
  event.preventDefault();
  const login = get("login").value.trim();
  const password = get("password").value;
  const error = get("error");
  error.hidden = true;
  const controls = document.querySelectorAll("button,input");
  controls.forEach(control => control.disabled = true);
  try {
    if (registering && password !== get("confirmation").value) {
      throw new Error("Пароли не совпадают.");
    }
    const response = await fetch(registering ? "/api/register" : "/api/login", {
      method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({login,password})
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    new BroadcastChannel("minobr-accounts").postMessage("login");
    location.replace("/");
  } catch (reason) {
    error.textContent = reason instanceof TypeError ? "Проверьте, запущено ли приложение." : reason.message;
    error.hidden = false;
    controls.forEach(control => control.disabled = false);
  }
});
