"use strict";
const bridge = window.granumDesktop;
const byId = (id) => document.getElementById(id);
const render = (state) => {
  const failed = state.phase === "failed";
  byId("heading").textContent = failed ? "Let's get you reconnected." : "Make every sample count.";
  byId("message").textContent = state.message;
  byId("error").textContent = state.error;
  byId("retry").hidden = !failed;
  byId("details").hidden = !failed;
  byId("progress").hidden = failed;
};
for (const action of ["minimize", "maximize", "close", "retry"]) byId(action).addEventListener("click", () => {
  bridge[action]().catch((error) => render({ phase: "failed", message: "The action could not finish.", error: error.message }));
});
const failure = (error) => render({ phase: "failed", message: "The action could not finish.", error: error.message });
byId("logs").addEventListener("click", () => bridge.openLogs().catch(failure));
bridge.onStartup(render);
bridge.startup().then(render).catch(failure);
