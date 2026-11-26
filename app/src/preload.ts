import { contextBridge, ipcRenderer } from "electron";

// Narrow bridge. No token, no secret, no generic IPC, no Node objects are exposed.
const bridge: ObaiBridge = {
  api: (method, path, body) => ipcRenderer.invoke("obai:api", String(method), String(path), body),
  approveDesign: (args) => ipcRenderer.invoke("obai:approve-design", args),
  approveGroup: (args) => ipcRenderer.invoke("obai:approve-group", args),
  acceptOrsd: (args) => ipcRenderer.invoke("obai:accept-orsd", args),
  acceptCq: (args) => ipcRenderer.invoke("obai:accept-cq", args),
  registerSource: (args) => ipcRenderer.invoke("obai:register-source", args),
  confirmSourceMove: (args) => ipcRenderer.invoke("obai:confirm-source-move", args),
  startRun: (args) => ipcRenderer.invoke("obai:start-run", args),
  ownerKeyInfo: () => ipcRenderer.invoke("obai:owner-key-info"),
  createOwnerKey: () => ipcRenderer.invoke("obai:create-owner-key"),
  enrollOwnerKey: () => ipcRenderer.invoke("obai:enroll-owner-key"),
  info: () => ipcRenderer.invoke("obai:info"),
  i18n: () => ipcRenderer.invoke("obai:i18n"),
  smokeReport: (result) => ipcRenderer.invoke("obai:smoke-report", result),
};
contextBridge.exposeInMainWorld("obai", bridge);
