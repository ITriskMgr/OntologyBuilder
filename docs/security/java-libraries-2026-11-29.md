# Java libraries inside ROBOT and WIDOCO (2026-11-29)

**Scope:** the libraries recorded inside the two pinned jars (BACKLOG 48). **Method:** `scripts/scan_jars.py --osv` reads each jar's `META-INF/maven/*/*/pom.properties` and looks every library up in [OSV](https://osv.dev). Only public library names and versions were sent. Libraries shaded without that file are not covered.

**Result (reviewed on 2026-11-29, in force since 0.1.58): none of the 37 matches was found to be reachable.** This is not a proof that none is. Each match has one of two verdicts:
- **excluded** (26): what the flaw needs is missing by construction, from how OntologyBuilder runs the tool. The reason says what is missing.
- **not seen** (11): the vulnerable code was not loaded in the test runs. Those runs used synthetic data only, so other inputs could differ. Other limits are named where they apply.

**Found by the review and fixed in 0.1.58 (BACKLOG 62).** WIDOCO tries to open web addresses that the ontology names (its imports). Its sandbox could be lost when the engine already ran inside a sandbox that allows the network, and ROBOT had no sandbox.

The jars are pinned by SHA-256 and are not modified here. A fix comes from a newer ROBOT or WIDOCO release (BACKLOG 61); on 2026-11-29 both were the latest on GitHub.

| Jar | Libraries | Matches | Critical | High | Moderate | Low |
|---|---|---|---|---|---|---|
| ROBOT 1.9.11 | 107 | 36 | 1 | 14 | 16 | 5 |
| WIDOCO 1.4.26 | 59 | 1 | 0 | 1 | 0 | 0 |

## How the tools are run
All of this is fixed by the engine (`engine/obai/javarun.py`, `quality.py`, `compat.py`, `docs.py`). It covers these runs only, not other uses of the jars.
- **Commands:** ROBOT runs `reason` with HermiT, `reason` with ELK, `reason` with HermiT and axiom generators, and `validate-profile`, always with fixed arguments. WIDOCO runs with one fixed set of arguments.
- **Input:** one file in a new temporary folder. ROBOT's is Turtle that rdflib has just written; it can hold text from imports. WIDOCO's is the Turtle that the build wrote and checked.
- **Network:** all access is denied, or the tool does not run.
- **Java:** deserialization is refused, the environment is fixed, and temporary files stay in that folder. Runs have a time limit, and ROBOT at most 2 GB of heap.
- **Not restricted:** reading and writing files as the user, and starting other programs.

**No untrusted JSON.** In ROBOT, Jackson was loaded before the input file was opened. ROBOT's code reads its built-in context, `obo_context.jsonld`, from the pinned jar. If ROBOT cannot read the Turtle, it tries its other parsers on the same file, including JSON and XML ones. That file starts with `@prefix`, which is not valid JSON or XML.

## Tests behind the verdicts (synthetic demo project, network denied)
- **Classes loaded** (`-Xlog:class+load`): each ROBOT command on a normal graph and on one with `${script:…}`, `${url:…}`, `${dns:…}`, YAML-like and JSON-like text in a comment; one HermiT run on broken Turtle, and one WIDOCO run. Nothing was loaded from Commons Text, SnakeYAML, BeanUtils, Commons Lang, MIME4J or Log4j. "Loaded" does not mean "reached", and "not loaded" holds for these inputs only.
- **Java deserialization:** with `-Djdk.serialFilter=!*`, the four ROBOT commands and WIDOCO succeeded, and the filter logged no attempt. A control program that deserializes an object was rejected.
- **Contents:** neither jar has Janino, Spring or a script engine, and the Java runtime has no script engine. ROBOT's `logback.xml` is inside its jar.
- **Addresses:** WIDOCO asked for the address of the import, and changing that address changed what it asked for. Changing the licence address did not. ROBOT loaded no HTTP or socket connection class. `engine/tests/test_javarun.py` repeats the import test, with a control that reaches a local server.

Repeat the review when a jar, a command or the Java version changes, or when the scan finds a new match.

## ROBOT

| Severity | Library | Advisory | Verdict | Why |
|---|---|---|---|---|
| critical | commons-text 1.9 | [CVE-2022-42889](https://osv.dev/vulnerability/GHSA-599f-7c49-w659) | **not seen** | no Commons Text class was loaded, even with `${script:…}`, `${url:…}` and `${dns:…}` in a comment. The runtime has no script engine, and the network is denied |
| high | jackson-core 2.18.8 | [CVE-2026-89425](https://osv.dev/vulnerability/GHSA-7hhh-6rmp-j9qf) | **excluded** | no untrusted JSON is parsed (see above); memory use only |
| high | jackson-core 2.18.8 | [CVE-2026-89407](https://osv.dev/vulnerability/GHSA-p6pp-m3f8-5c89) | **excluded** | no untrusted JSON is parsed (see above); CPU use only, within the time limit |
| high | jackson-databind 2.11.3 | [CVE-2021-46877](https://osv.dev/vulnerability/GHSA-3x8x-79m2-3w2w) | **excluded** | needs Java deserialization, which is refused |
| high | jackson-databind 2.11.3 | [CVE-2020-36518](https://osv.dev/vulnerability/GHSA-57j2-w4cx-62h2) | **excluded** | no untrusted JSON is parsed (see above) |
| high | jackson-databind 2.11.3 | [CVE-2026-91777](https://osv.dev/vulnerability/GHSA-cxp5-3px4-pw24) | **excluded** | no untrusted JSON is parsed (see above) |
| high | jackson-databind 2.11.3 | [CVE-2026-54512](https://osv.dev/vulnerability/GHSA-j3rv-43j4-c7qm) | **excluded** | no untrusted JSON is parsed (see above) |
| high | jackson-databind 2.11.3 | [CVE-2022-42003](https://osv.dev/vulnerability/GHSA-jjjh-jjxp-wpff) | **excluded** | no untrusted JSON is parsed (see above) |
| high | jackson-databind 2.11.3 | [CVE-2022-42004](https://osv.dev/vulnerability/GHSA-rgv9-q543-rqg4) | **excluded** | no untrusted JSON is parsed (see above) |
| high | jackson-databind 2.11.3 | [CVE-2026-54513](https://osv.dev/vulnerability/GHSA-rmj7-2vxq-3g9f) | **excluded** | no untrusted JSON is parsed (see above) |
| high | jackson-databind 2.11.3 | [CVE-2026-91776](https://osv.dev/vulnerability/GHSA-wv8q-qhhj-9h54) | **excluded** | no untrusted JSON is parsed (see above) |
| high | guava 31.1-jre | [CVE-2026-102554](https://osv.dev/vulnerability/GHSA-xxph-c9ww-hj94) | **excluded** | needs Java deserialization, which is refused |
| high | commons-beanutils 1.9.4 | [CVE-2025-48734](https://osv.dev/vulnerability/GHSA-wxr5-93ph-8wr9) | **not seen** | no BeanUtils class was loaded |
| high | jena-core 3.17.0 | [CVE-2021-39239](https://osv.dev/vulnerability/GHSA-7rp6-w7mg-h8rw) | **not seen** | only Jena's exception class was loaded, no XML reader. The input is Turtle, and the network is denied |
| high | snakeyaml 1.31 | [CVE-2022-1471](https://osv.dev/vulnerability/GHSA-mjmj-j48q-9wg2) | **not seen** | no SnakeYAML class was loaded; the commands read no YAML |
| moderate | logback-core 1.5.6 | [CVE-2025-11226](https://osv.dev/vulnerability/GHSA-25qh-j22f-pwp8) | **excluded** | needs Janino and Spring (neither is in the jar) and a changed logback configuration or environment variable |
| moderate | logback-core 1.5.6 | [CVE-2024-12798](https://osv.dev/vulnerability/GHSA-pr98-23f8-jwxv) | **excluded** | needs Janino (not in the jar) and a changed logback configuration or environment variable |
| moderate | jackson-databind 2.11.3 | [CVE-2026-50193](https://osv.dev/vulnerability/GHSA-3wrr-7qpf-2prh) | **excluded** | no untrusted JSON is parsed (see above) |
| moderate | jackson-databind 2.11.3 | [CVE-2026-59889](https://osv.dev/vulnerability/GHSA-5gvw-p9qm-jgwh) | **excluded** | no untrusted JSON is parsed (see above) |
| moderate | jackson-databind 2.11.3 | [CVE-2026-54515](https://osv.dev/vulnerability/GHSA-5jmj-h7xm-6q6v) | **excluded** | no untrusted JSON is parsed (see above) |
| moderate | jackson-databind 2.11.3 | [CVE-2026-83557](https://osv.dev/vulnerability/GHSA-gx83-3vf8-gh7j) | **excluded** | no untrusted JSON is parsed (see above) |
| moderate | jackson-databind 2.11.3 | [CVE-2026-54514](https://osv.dev/vulnerability/GHSA-hgj6-7826-r7m5) | **excluded** | no untrusted JSON is parsed (see above). The network is denied |
| moderate | jackson-databind 2.11.3 | [CVE-2026-77310](https://osv.dev/vulnerability/GHSA-vvgp-rfg2-7rr6) | **excluded** | no untrusted JSON is parsed (see above). The network is denied |
| moderate | jackson-databind 2.11.3 | [CVE-2026-19032](https://osv.dev/vulnerability/GHSA-wjgm-6hv5-3cvf) | **excluded** | no untrusted JSON is parsed (see above) |
| moderate | guava 31.1-jre | [CVE-2023-2976](https://osv.dev/vulnerability/GHSA-7g45-4rm6-3mm3) | **not seen** | `FileBackedOutputStream` was not loaded. Temporary files go to a new folder that only the user can read |
| moderate | commons-lang 2.6 | [CVE-2025-48924](https://osv.dev/vulnerability/GHSA-j288-q9x7-2f5v) | **not seen** | no Commons Lang class was loaded; a crash of the tool at most |
| moderate | commons-lang3 3.11 | [CVE-2025-48924](https://osv.dev/vulnerability/GHSA-j288-q9x7-2f5v) | **not seen** | no Commons Lang class was loaded; a crash of the tool at most |
| moderate | apache-mime4j-core 0.7.2 | [CVE-2024-21742](https://osv.dev/vulnerability/GHSA-jw7r-rxff-gv24) | **excluded** | affects programs that compose e-mail; nothing here does |
| moderate | log4j-api 2.24.3 | [CVE-2026-49844](https://osv.dev/vulnerability/GHSA-qv9r-c865-cp47) | **not seen** | no Log4j class was loaded; it makes malformed log output, not code execution |
| moderate | snakeyaml 1.31 | [CVE-2022-38752](https://osv.dev/vulnerability/GHSA-9w3m-gqgf-c4p9) | **not seen** | no SnakeYAML class was loaded; the commands read no YAML |
| moderate | snakeyaml 1.31 | [CVE-2022-41854](https://osv.dev/vulnerability/GHSA-w37g-rhq8-7m4j) | **not seen** | no SnakeYAML class was loaded; the commands read no YAML |
| low | logback-core 1.5.6 | [CVE-2024-12801](https://osv.dev/vulnerability/GHSA-6v67-2wr5-gvf4) | **excluded** | needs a changed logback configuration; ROBOT's is inside the pinned jar. The network is denied |
| low | logback-core 1.5.6 | [CVE-2026-10532](https://osv.dev/vulnerability/GHSA-jhq6-gfmj-v8fx) | **excluded** | needs logback's socket server: none is started. Deserialization is refused and the network denied |
| low | logback-core 1.5.6 | [CVE-2026-9828](https://osv.dev/vulnerability/GHSA-p47f-322f-whfh) | **excluded** | needs logback's socket server: none is started. Deserialization is refused and the network denied |
| low | logback-core 1.5.6 | [CVE-2026-1225](https://osv.dev/vulnerability/GHSA-qqpg-mvqg-649v) | **excluded** | needs a changed logback configuration; ROBOT's is inside the pinned jar |
| low | guava 31.1-jre | [CVE-2020-8908](https://osv.dev/vulnerability/GHSA-5mg8-w23w-74h3) | **not seen** | `com.google.common.io.Files` was not loaded. Temporary files go to a new folder that only the user can read |

## WIDOCO

| Severity | Library | Advisory | Verdict | Why |
|---|---|---|---|---|
| high | guava 33.4.0-jre | [CVE-2026-102554](https://osv.dev/vulnerability/GHSA-xxph-c9ww-hj94) | **excluded** | needs Java deserialization, which is refused |
