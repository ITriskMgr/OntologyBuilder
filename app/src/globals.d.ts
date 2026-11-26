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
interface ObaiInfo {
  shellVersion: string;
  smoke: boolean;
  smokeApprovals: boolean;
}
interface ObaiBridge {
  api(method: string, path: string, body?: unknown): Promise<any>;
  approveDesign(args: ObaiApproveDesignArgs): Promise<any>;
  approveGroup(args: ObaiApproveGroupArgs): Promise<any>;
  acceptOrsd(args: { revision: number; digest: string }): Promise<any>;
  acceptCq(args: { cq: string; revision: number; digest: string }): Promise<any>;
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
