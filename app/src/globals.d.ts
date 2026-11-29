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
interface ObaiInfo {
  shellVersion: string;
  smoke: boolean;
  smokeApprovals: boolean;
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
  deprecateTerm(args: { term: string; replacement?: string | null; note: string }): Promise<any>;
  applyImport(args: { import: string; rows?: number[] }): Promise<any>;
  exportWorkbook(args: { group?: string; audience: "internal" | "external" }): Promise<any>;
  importWorkbook(): Promise<any>;
  backupProject(args: { include_private: boolean }): Promise<any>;
  restoreProject(): Promise<any>;
  openRestored(): Promise<any>;
  ownerKeyInfo(): Promise<any>;
  createOwnerKey(): Promise<any>;
  enrollOwnerKey(): Promise<any>;
  info(): Promise<ObaiInfo>;
  i18n(): Promise<{ en: Record<string, string>; fr: Record<string, string> }>;
  smokeReport(result: unknown): Promise<void>;
}
interface Window {
  obai: ObaiBridge;
}
