"use strict";
const theme = new URLSearchParams(location.search).get("theme");
document.documentElement.dataset.theme = ["light", "dark", "system"].includes(theme) ? theme : "system";
