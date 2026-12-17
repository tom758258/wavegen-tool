"use strict";

const { contextBridge } = require("electron");

contextBridge.exposeInMainWorld("wavegenDesktop", true);
