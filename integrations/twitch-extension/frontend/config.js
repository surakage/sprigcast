"use strict";
// The broadcaster's setup page: a pairing code for SprigCast.
const EBS = "https://extension.slothbloom.com";
let token = "";
window.Twitch.ext.onAuthorized((auth) => { token = auth.token; });
document.getElementById("pair").addEventListener("click", async () => {
  const out = document.getElementById("code");
  out.textContent = "…";
  try {
    const response = await fetch(`${EBS}/v1/pair/start`, { method: "POST", headers: { authorization: `Bearer ${token}` } });
    const body = await response.json();
    out.textContent = response.ok ? body.code : (body.error || "Couldn't get a code. Try again.");
  } catch {
    out.textContent = "Couldn't reach SprigCast's helper. Try again in a minute.";
  }
});
