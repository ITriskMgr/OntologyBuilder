# Java libraries inside ROBOT and WIDOCO (2026-11-29)

**Scope:** the libraries recorded inside the two pinned jars (BACKLOG 48). **Method:** `scripts/scan_jars.py --osv` reads each jar's `META-INF/maven/*/*/pom.properties` and looks every library up in [OSV](https://osv.dev). Only public library names and versions were sent. Libraries shaded without that file are not covered.

**A match is not an exploit.** It means the bundled version is affected. Whether OntologyBuilder can reach the flaw has not been analysed. What limits exposure today: both tools run locally as separate processes. ROBOT reads Turtle that the engine has parsed and written again. It can hold text from locked imports, but ROBOT never opens an import or a source document itself. WIDOCO reads the built ontology with the network denied. ROBOT itself is not run with the network denied.

The jars are pinned by SHA-256 and are not modified here. A fix comes from a newer ROBOT or WIDOCO release (BACKLOG 61); on 2026-11-29 both were the latest on GitHub.

| Jar | Libraries | Matches | Critical | High | Moderate | Low |
|---|---|---|---|---|---|---|
| ROBOT 1.9.11 | 107 | 36 | 1 | 14 | 16 | 5 |
| WIDOCO 1.4.26 | 59 | 1 | 0 | 1 | 0 | 0 |

## ROBOT

| Severity | Library | Version | Advisory |
|---|---|---|---|
| critical | org.apache.commons:commons-text | 1.9 | [CVE-2022-42889](https://osv.dev/vulnerability/GHSA-599f-7c49-w659) |
| high | com.fasterxml.jackson.core:jackson-core | 2.18.8 | [CVE-2026-89425](https://osv.dev/vulnerability/GHSA-7hhh-6rmp-j9qf) |
| high | com.fasterxml.jackson.core:jackson-core | 2.18.8 | [CVE-2026-89407](https://osv.dev/vulnerability/GHSA-p6pp-m3f8-5c89) |
| high | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2021-46877](https://osv.dev/vulnerability/GHSA-3x8x-79m2-3w2w) |
| high | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2020-36518](https://osv.dev/vulnerability/GHSA-57j2-w4cx-62h2) |
| high | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2026-91777](https://osv.dev/vulnerability/GHSA-cxp5-3px4-pw24) |
| high | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2026-54512](https://osv.dev/vulnerability/GHSA-j3rv-43j4-c7qm) |
| high | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2022-42003](https://osv.dev/vulnerability/GHSA-jjjh-jjxp-wpff) |
| high | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2022-42004](https://osv.dev/vulnerability/GHSA-rgv9-q543-rqg4) |
| high | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2026-54513](https://osv.dev/vulnerability/GHSA-rmj7-2vxq-3g9f) |
| high | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2026-91776](https://osv.dev/vulnerability/GHSA-wv8q-qhhj-9h54) |
| high | com.google.guava:guava | 31.1-jre | [CVE-2026-102554](https://osv.dev/vulnerability/GHSA-xxph-c9ww-hj94) |
| high | commons-beanutils:commons-beanutils | 1.9.4 | [CVE-2025-48734](https://osv.dev/vulnerability/GHSA-wxr5-93ph-8wr9) |
| high | org.apache.jena:jena-core | 3.17.0 | [CVE-2021-39239](https://osv.dev/vulnerability/GHSA-7rp6-w7mg-h8rw) |
| high | org.yaml:snakeyaml | 1.31 | [CVE-2022-1471](https://osv.dev/vulnerability/GHSA-mjmj-j48q-9wg2) |
| moderate | ch.qos.logback:logback-core | 1.5.6 | [CVE-2025-11226](https://osv.dev/vulnerability/GHSA-25qh-j22f-pwp8) |
| moderate | ch.qos.logback:logback-core | 1.5.6 | [CVE-2024-12798](https://osv.dev/vulnerability/GHSA-pr98-23f8-jwxv) |
| moderate | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2026-50193](https://osv.dev/vulnerability/GHSA-3wrr-7qpf-2prh) |
| moderate | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2026-59889](https://osv.dev/vulnerability/GHSA-5gvw-p9qm-jgwh) |
| moderate | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2026-54515](https://osv.dev/vulnerability/GHSA-5jmj-h7xm-6q6v) |
| moderate | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2026-83557](https://osv.dev/vulnerability/GHSA-gx83-3vf8-gh7j) |
| moderate | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2026-54514](https://osv.dev/vulnerability/GHSA-hgj6-7826-r7m5) |
| moderate | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2026-77310](https://osv.dev/vulnerability/GHSA-vvgp-rfg2-7rr6) |
| moderate | com.fasterxml.jackson.core:jackson-databind | 2.11.3 | [CVE-2026-19032](https://osv.dev/vulnerability/GHSA-wjgm-6hv5-3cvf) |
| moderate | com.google.guava:guava | 31.1-jre | [CVE-2023-2976](https://osv.dev/vulnerability/GHSA-7g45-4rm6-3mm3) |
| moderate | commons-lang:commons-lang | 2.6 | [CVE-2025-48924](https://osv.dev/vulnerability/GHSA-j288-q9x7-2f5v) |
| moderate | org.apache.commons:commons-lang3 | 3.11 | [CVE-2025-48924](https://osv.dev/vulnerability/GHSA-j288-q9x7-2f5v) |
| moderate | org.apache.james:apache-mime4j-core | 0.7.2 | [CVE-2024-21742](https://osv.dev/vulnerability/GHSA-jw7r-rxff-gv24) |
| moderate | org.apache.logging.log4j:log4j-api | 2.24.3 | [CVE-2026-49844](https://osv.dev/vulnerability/GHSA-qv9r-c865-cp47) |
| moderate | org.yaml:snakeyaml | 1.31 | [CVE-2022-38752](https://osv.dev/vulnerability/GHSA-9w3m-gqgf-c4p9) |
| moderate | org.yaml:snakeyaml | 1.31 | [CVE-2022-41854](https://osv.dev/vulnerability/GHSA-w37g-rhq8-7m4j) |
| low | ch.qos.logback:logback-core | 1.5.6 | [CVE-2024-12801](https://osv.dev/vulnerability/GHSA-6v67-2wr5-gvf4) |
| low | ch.qos.logback:logback-core | 1.5.6 | [CVE-2026-10532](https://osv.dev/vulnerability/GHSA-jhq6-gfmj-v8fx) |
| low | ch.qos.logback:logback-core | 1.5.6 | [CVE-2026-9828](https://osv.dev/vulnerability/GHSA-p47f-322f-whfh) |
| low | ch.qos.logback:logback-core | 1.5.6 | [CVE-2026-1225](https://osv.dev/vulnerability/GHSA-qqpg-mvqg-649v) |
| low | com.google.guava:guava | 31.1-jre | [CVE-2020-8908](https://osv.dev/vulnerability/GHSA-5mg8-w23w-74h3) |

## WIDOCO

| Severity | Library | Version | Advisory |
|---|---|---|---|
| high | com.google.guava:guava | 33.4.0-jre | [CVE-2026-102554](https://osv.dev/vulnerability/GHSA-xxph-c9ww-hj94) |
