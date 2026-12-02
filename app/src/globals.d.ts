// Types shared by preload (exposes) and renderer (consumes). Ambient, no runtime code.
interface ObaiApproveDesignArgs {
  design: string;
  revision: number;
  digest: string;
  expected_revision?: number;
}
interface ObaiApproveGroupArgs {
  group: string;
  members: { proposal: string; revision: number; hash: string }[];
  design_digest: string;
  expected_revision?: number;
}
interface ObaiImportArgs {
  id: string; version: string; license: string; replace: boolean; expected_revision?: number;
}
interface ObaiRegisterArgs {
  kind: "file" | "folder" | "url";
  rights: string;
  confidential: boolean;
  authority: string;
  url?: string;
  lead?: boolean;
}
interface ObaiStartRunArgs {
  provider: string;
  model?: string;
  budget_usd?: number;
  price?: { input: number; output: number };
  resume?: string;
}
// Every call that changes the open project reloads the page; `lang` is the language to show it in again.
interface ObaiSwitchArgs {
  lang: "en" | "fr";
}
interface ObaiNewProjectArgs extends ObaiSwitchArgs {
  name: string;
  base_iri: string;
  owner: string;
  data_origin: string;
}
interface ObaiInfo {
  shellVersion: string;
  smoke: boolean;
  smokeApprovals: boolean;
  lang: "en" | "fr"; // the saved choice
  reloaded: { lang: "en" | "fr"; opened: string } | null;
}
interface ObaiBridge {
  api(method: string, path: string, body?: unknown): Promise<any>;
  approveDesign(args: ObaiApproveDesignArgs): Promise<any>;
  approveGroup(args: ObaiApproveGroupArgs): Promise<any>;
  acceptSafeguards(args: { digest: string }): Promise<any>;
  acceptOrsd(args: { revision: number; digest: string }): Promise<any>;
  acceptCq(args: { cq: string; revision: number; digest: string }): Promise<any>;
  registerSource(args: ObaiRegisterArgs): Promise<any>;
  confirmSourceMove(args: { source: string }): Promise<any>;
  startRun(args: ObaiStartRunArgs): Promise<any>;
  publishAuthorize(args: { version: string; kind: "folder" | "git"; tag?: boolean }): Promise<any>;
  verifyConsumer(args: { useLast?: boolean }): Promise<any>;
  openDocs(args: { version: string; lang: "en" | "fr" }): Promise<any>;
  smokeTouch(): Promise<any>;
  rejectProposals(args: { members: { proposal: string; revision: number; hash: string }[]; reason: string }): Promise<any>;
  importVocabulary(args: ObaiImportArgs): Promise<any>;
  continueAnyway(args: { warning: string }): Promise<any>;
  deprecateTerm(args: { term: string; replacement?: string | null; note: string }): Promise<any>;
  applyImport(args: { import: string; rows?: number[] }): Promise<any>;
  exportWorkbook(args: { group?: string; audience: "internal" | "external" }): Promise<any>;
  importWorkbook(): Promise<any>;
  backupProject(args: { include_private: boolean }): Promise<any>;
  restoreProject(): Promise<any>;
  openRestored(args: ObaiSwitchArgs): Promise<any>;
  newProject(args: ObaiNewProjectArgs): Promise<any>;
  openProject(args: ObaiSwitchArgs): Promise<any>;
  openRecent(args: ObaiSwitchArgs & { id: string }): Promise<any>;
  openExample(args: ObaiSwitchArgs): Promise<any>;
  recentProjects(): Promise<{ id: string; name: string; path: string; found: boolean }[]>;
  ownerKeyInfo(): Promise<any>;
  createOwnerKey(): Promise<any>;
  enrollOwnerKey(): Promise<any>;
  info(): Promise<ObaiInfo>;
  saveLang(lang: "en" | "fr"): Promise<any>;
  i18n(): Promise<{ en: Record<string, string>; fr: Record<string, string> }>;
  smokeReport(result: unknown): Promise<void>;
}
interface Window {
  obai: ObaiBridge;
}
