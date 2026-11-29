# Website handoff: OntologyBuilder page on leger.ca

**For:** the website agent for leger.ca. The site is static, hosted at GoDaddy, with French and English on one page.
**Task:** the OntologyBuilder AI page is live at **https://www.leger.ca/ontologybuilder/**, with its home page card and the links from the related pages. Update it with the corrections in §0.1. The rest of this document is the reference for the page.
**Source of truth:** this document and https://github.com/ITriskMgr/OntologyBuilder. Take every figure from here or from the repository, never from memory.
**Prepared:** 2026-11-27, at app version 0.1.34. **Updated:** 2026-11-29, at 0.1.38 (pre-release): the page is live and needs three corrections (§0.1), and both benchmark runs are done.

## 0. Read first: what is live and what isn't
| Link | State on 2026-11-29 | What to do |
|---|---|---|
| https://github.com/ITriskMgr/OntologyBuilder | **Live.** The source code was published on 2026-11-27, on the owner's instruction. | Link it as the source code. It holds code only: there is no download or release there yet (§3.1). |
| https://www.leger.ca/formationconto/ | **Live** (200). | Keep the link. Don't describe its contents beyond §3. |
| https://www.leger.ca/ontologybuilder/ | **Live** (200), without the slash too (301). Its file is dated 2026-11-27, 15:46 GMT, and it doesn't link the source code yet. | Make the corrections in §0.1. |

### 0.1 Corrections to the live page (seen on 2026-11-29)
| Where | It says now | Change to |
|---|---|---|
| Source code and contact | « Code source sur GitHub : à venir. » / "Source code on GitHub: coming." | Link https://github.com/ITriskMgr/OntologyBuilder as the source code, not a download: « Code source sur GitHub » / "Source code on GitHub". |
| Key facts, Licence row | CC BY-NC 4.0 | Remove the row (§2). The code is under Apache-2.0, not CC BY-NC 4.0. The footer also says CC BY-NC 4.0: leave it unless the owner says otherwise. |
| CRGO, under Ontologies and training | « Résultats à venir. » / "Results pending." | « Deux essais sont terminés ; leurs résultats ne sont pas publics. » / "Two runs are done; their results are not public." |

The status section (« Aucun résultat de banc d'essai n'est encore public » / "No benchmark results are public yet") is still right: leave it.

## 1. What OntologyBuilder AI is (base wording)

**EN:** OntologyBuilder AI is a desktop app for macOS that helps an ontology owner turn authoritative sources into a reviewed OWL ontology. You state the questions the ontology must answer, register your documents with their usage rights, and approve a design. Language models then propose candidate terms, and each one cites the passage it came from. You review and approve every change yourself; each approval is signed on your Mac with Touch ID or your password. The app checks the result with a reasoner and turns your competency questions into SPARQL tests with exact expected answers. It produces a versioned release, with bilingual documentation, that another person can verify and reproduce. Everything runs on your computer. Cloud models are used only if you choose them, and confidential sources never go to the cloud.

**FR :** OntologyBuilder AI est une application macOS qui aide le responsable d'une ontologie à transformer des sources faisant autorité en une ontologie OWL révisée. Vous énoncez les questions auxquelles l'ontologie doit répondre, vous inscrivez vos documents avec leurs droits d'utilisation et vous approuvez une conception. Des modèles de langage proposent ensuite des termes candidats, chacun appuyé sur le passage dont il est tiré. Vous révisez et approuvez vous-même chaque changement ; chaque approbation est signée sur votre Mac avec Touch ID ou votre mot de passe. L'application vérifie le résultat avec un raisonneur et transforme vos questions de compétence en tests SPARQL dont les réponses attendues sont exactes. Elle produit une version publiée, documentée en français et en anglais, qu'une autre personne peut vérifier et reproduire. Tout se fait sur votre ordinateur : les modèles infonuagiques ne sont utilisés que si vous les choisissez, et les sources confidentielles n'y sont jamais envoyées.

One-line summary for the home card:
- **EN:** From your sources to a reviewed, tested OWL ontology: AI proposes, you decide. For macOS, in development.
- **FR :** De vos sources à une ontologie OWL révisée et testée : l'IA propose, vous décidez. Pour macOS, en développement.

## 2. Key facts
| Item | Value |
|---|---|
| Status | **Pre-release, in development** (version 0.1.x). Not yet available for download. |
| Platform | macOS 26 or later, Apple silicon. Desktop app, plus a command-line tool (`obai`) and an MCP server for AI agents. |
| Languages | Interface and documentation in English and French |
| Lifecycle | Requirements and competency questions → sources with rights → design specification → AI-proposed candidates → owner review → reasoning and tests → versioned release |
| Model providers | Six, chosen per run: Claude, OpenAI, Gemini (cloud); oMLX, Ollama, LM Studio (local, on the Mac) |
| Owner control | Every approval, rejection, paid run and publication is signed by the owner's Secure Enclave key (Touch ID or password). AI agents can read, propose and validate, never approve. |
| Paid runs | Estimated before they start. The owner signs a spending cap, which is enforced on every call. |
| Quality checks | OWL reasoning (HermiT, ELK); competency questions as exact-answer SPARQL tests; a quality gate before release |
| Release formats | Turtle, RDF/XML, JSON-LD, N-Triples; bilingual HTML documentation; checksums that a consumer can verify |
| Extension mode | Adds a module to an existing ontology while keeping its identifiers and the answers to its existing queries |
| Review tools | Inbox, graph and tree views, differences between versions, Excel review workbooks, keyboard review |
| Accessibility | Automated WCAG 2.1 A/AA checks (axe-core) on every screen in EN and FR: no violations. No manual screen-reader test yet. |
| Licence | The source code on GitHub is under Apache-2.0. **Don't state a licence on the page** until the first release (§9): there is no app to download yet, and the page must not suggest there is. |

## 3. Mandatory messages (do not omit or soften)
1. **Pre-release.** Say "in development" / « en développement ». No download button, no price, no release date. Never write "available now", "released", "certified" or "production-ready".
2. **The ontologies were not built with it.** CRGO, FCGO, CAO, AAO and CyberSecOnto are separate projects that came before the app. Never write "built with OntologyBuilder". You can say that the app grew out of building them, and that CRGO is its reference test case (§4).
3. **No benchmark results yet.** Two benchmark runs against CRGO are done, one with a cloud model and one with a local model, but their results are not public. Don't compare the models on the page. Publish no figures until the owner releases them.
4. **AI proposes, the owner decides.** Never suggest the app builds ontologies automatically or without review.
5. **No endorsement.** The app is not affiliated with or endorsed by Anthropic, OpenAI, Google, or the makers of oMLX, Ollama, LM Studio, Protégé, ROBOT or WIDOCO. Name them in text only, with no logos.
6. **Training page.** Only say that ontology training material is offered in English and French at /formationconto/. Don't describe its content or claim it teaches the app unless the owner confirms it.

Short banner:
- **EN:** In development. Not yet available for download.
- **FR :** En développement. Pas encore offert en téléchargement.

## 4. How it connects to the rest of the site
| Target | URL | Relation to state on the page |
|---|---|---|
| CRGO | /crgo/ | The default profile, and the reference for the app's benchmark: CRGO 0.11.2, founding modules and IAM. Two runs done; results not public. |
| FCGO | /fcgo/ | A sibling ontology. The app's specification uses it as a future test: rebuild it independently and compare. |
| CAO | /cao/ | A sibling ontology, also a future rebuild test. |
| AAO | /aao/ | A sibling ontology about AI agents and their operation. |
| CyberSecOnto | /cyberseconto/ | A related research ontology. |
| Ontology training | /formationconto/ | Training material, EN and FR (see §0 and §3.6). |
| AgentFlow+ | /agentflowplus/ | Another of the author's apps. Same principle: AI proposes, people approve. No integration exists; don't claim one. |
| Metadata Workbench | /metadata-workbench/ | Another app; link it in "Other projects" only. |
| CyberRiskGuardian | https://cyberriskguardian.ca/ | The risk tool that CRGO describes. Link it from the CRGO row. |
| Source code | https://github.com/ITriskMgr/OntologyBuilder | Public. Link it as the source code, not as a download. |

Link only public targets. Several ITriskMgr repositories are private; don't link anything that isn't in this table.

## 5. Page structure (model it on /aao/)
Reuse the existing page shell. Don't design a new one.
1. **Title and one-line summary, status banner** (§3).
2. **What it does:** the four stages (define, gather, design and build, publish), one short paragraph each, with the wording from §1.
3. **What stays yours:** owner-signed decisions, local files, the choice of local or cloud models, rights carried through to release.
4. **How it checks its work:** reasoning, exact-answer competency tests, a quality gate, verifiable releases.
5. **Key facts:** the table in §2.
6. **Ontologies and training:** the rows of §4 for CRGO, FCGO, CAO, AAO, CyberSecOnto and the training page.
7. **Status and roadmap:** pre-release. The source code is public. A release of the app follows an updated Java runtime, Apple notarization and the benchmark results. Don't give a date.
8. **Other projects:** AgentFlow+, Metadata Workbench.
9. **Source code and contact:** GitHub (§0), and the contact address already published in the site's contact section.

## 6. Site conventions observed on 2026-11-27 (follow them)
- **Address.** One folder per project with an `index.html`, served with a trailing slash. `/crgo`, `/fcgo`, `/cao` and `/aao` all answer 301 to the slash form. Do the same, so that https://www.leger.ca/ontologybuilder ends at `/ontologybuilder/`.
- **Languages.** The two languages live on one page: `<html lang="fr">`, each text in a pair of `<span lang="fr">…</span><span lang="en">…</span>`, and a `class="lang"` switch that saves the choice in `localStorage`. Copy that mechanism and the switch markup from /aao/.
- **Assets.** `/assets/leger-theme.css?v=2`, Google Fonts (Schibsted Grotesk, Source Serif 4), and the consent scripts `/assets/cmp/cookieconsent.umd.js`, `cmplus-consent.js` and `cmplus-events.js`, exactly as /aao/ loads them.
- **Home page.** Add a `<li>` card to the list in `<section id="projects">`, beside AgentFlow+ and Metadata Workbench. Use the same pattern: `<a href="/ontologybuilder/"><h3>OntologyBuilder AI</h3>`, then a `terms` tag (`En développement` / `In development`), then the bilingual one-liner from §1.
- **Related pages.** In the "Related" section of /crgo/, /fcgo/, /cao/ and /aao/, add one bilingual sentence that links to /ontologybuilder/. Use the relations in §4, and none of the claims ruled out in §3.2.
- **Head.** `<title>` and meta description in both languages, following the other project pages. Add a canonical link to `https://www.leger.ca/ontologybuilder/`.

## 7. Images
None exist yet. Screenshots must come from the app's **synthetic demo project**, never from the owner's real projects or the benchmark workspace. Ask the owner for them. Until they arrive, publish without images rather than with placeholders or stock pictures.

## 8. Before upload: checklist
- [ ] The GitHub link opens https://github.com/ITriskMgr/OntologyBuilder, and the page calls it source code, not a download.
- [ ] /formationconto/ returns 200. Otherwise the line has no link.
- [ ] Every message in §3 is present, in both languages.
- [ ] No licence, price, download, date or benchmark figure appears.
- [ ] The language switch works, and the choice persists across /, /ontologybuilder/ and /aao/.
- [ ] `/ontologybuilder` redirects to `/ontologybuilder/`. The home card and the four related-page links work.
- [ ] No horizontal scroll at phone width. The page passes the same accessibility check as the other pages.
- [ ] The owner has read the FR and EN text before upload. The owner uploads, or approves the upload.

## 9. When this page must change
- **First public release:** add the download, licence, system requirements and version, and link the GitHub release.
- **Benchmark report published by the owner:** add only the figures the owner releases, labelled as automatic alignment, not reviewed precision.
- **Training page live:** describe it as the owner states.
