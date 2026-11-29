import { contextBridge, ipcRenderer } from "electron";

// Narrow bridge. No token, no secret, no generic IPC, no Node objects are exposed.
const bridge: ObaiBridge = {
  api: (method, path, body) => ipcRenderer.invoke("obai:api", String(method), String(path), body),
  approveDesign: (args) => ipcRenderer.invoke("obai:approve-design", args),
  approveGroup: (args) => ipcRenderer.invoke("obai:approve-group", args),
  acceptSafeguards: (args) => ipcRenderer.invoke("obai:accept-safeguards", args),
  acceptOrsd: (args) => ipcRenderer.invoke("obai:accept-orsd", args),
  acceptCq: (args) => ipcRenderer.invoke("obai:accept-cq", args),
  registerSource: (args) => ipcRenderer.invoke("obai:register-source", args),
  confirmSourceMove: (args) => ipcRenderer.invoke("obai:confirm-source-move", args),
  startRun: (args) => ipcRenderer.invoke("obai:start-run", args),
  publishAuthorize: (args) => ipcRenderer.invoke("obai:publish-authorize", args),
  verifyConsumer: (args) => ipcRenderer.invoke("obai:verify-consumer", args),
  openDocs: (args) => ipcRenderer.invoke("obai:open-docs", args),
  smokeTouch: () => ipcRenderer.invoke("obai:smoke-touch"),
  rejectProposals: (args) => ipcRenderer.invoke("obai:reject", args),
  deprecateTerm: (args) => ipcRenderer.invoke("obai:deprecate", args),
  applyImport: (args) => ipcRenderer.invoke("obai:apply-import", args),
  exportWorkbook: (args) => ipcRenderer.invoke("obai:export-workbook", args),
  importWorkbook: () => ipcRenderer.invoke("obai:import-workbook"),
  backupProject: (args) => ipcRenderer.invoke("obai:backup", args),
  restoreProject: () => ipcRenderer.invoke("obai:restore"),
  openRestored: () => ipcRenderer.invoke("obai:open-restored"),
  ownerKeyInfo: () => ipcRenderer.invoke("obai:owner-key-info"),
  createOwnerKey: () => ipcRenderer.invoke("obai:create-owner-key"),
  enrollOwnerKey: () => ipcRenderer.invoke("obai:enroll-owner-key"),
  info: () => ipcRenderer.invoke("obai:info"),
  i18n: () => ipcRenderer.invoke("obai:i18n"),
  smokeReport: (result) => ipcRenderer.invoke("obai:smoke-report", result),
};
contextBridge.exposeInMainWorld("obai", bridge);
