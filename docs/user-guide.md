# OntologyBuilder AI: user guide

For the desktop app, version 0.1.94, on a Mac with Apple silicon and macOS 26 or later. Button names are those of the English interface. To switch language, use **Français** / **English** at the top right. Only the interface changes: term labels and definitions are always written in both languages.

> **Do not use Deprecate… in version 0.1.85 or earlier on a project you want to release.** There, a deprecated term makes the required check QA-SHACL-01 fail, so no new release can be made. A signed deprecation cannot be undone. This is fixed in version 0.1.86. Check the version at the top of the window first, and see [Retire a term](#retire-a-term).
>
> **If your app is older than 0.1.94:** where an older version works differently, this guide says so. Before 0.1.87, you must set the next version in the terminal. Before 0.1.90, the app cannot import a vocabulary or change a term's links. Before 0.1.91, type the text of notes, reasons, labels and definitions instead of pasting it: an invisible character in pasted text can block a project after you sign.

**Contents**
1. [How it works](#1-how-it-works)
2. [Before you start](#2-before-you-start)
3. [The screens](#3-the-screens)
4. [Create an ontology](#4-create-an-ontology)
5. [Propose terms with a model (optional)](#5-propose-terms-with-a-model-optional)
6. [Update an ontology](#6-update-an-ontology)
7. [Review with other people](#7-review-with-other-people)
8. [Publish and share a release](#8-publish-and-share-a-release)
9. [Back up, restore and stay safe](#9-back-up-restore-and-stay-safe)
10. [The terminal, for what the app cannot do](#10-the-terminal-for-what-the-app-cannot-do)
11. [Solve problems](#11-solve-problems)
12. [Keyboard shortcuts](#12-keyboard-shortcuts)

## 1. How it works

You describe what the ontology must answer, register your sources, and propose terms that the sources support. You then approve the exact content with your owner key, and the app builds, checks and packages a **release**.

| Word | Meaning |
|---|---|
| **Project** | A folder with your requirements, sources list, terms, decisions and releases. |
| **ORSD** | The requirements: the decision to support, who needs it, the use cases and the requirements. |
| **Competency question (CQ)** | A question the ontology must answer, with a SPARQL query, small test data and the exact expected answers. |
| **Source** | A document or web page that supports terms. |
| **Term** | A **class** (a kind of thing) or a **property** (a link between two things). |
| **Proposal** | A term that you can still change. It has an ID such as P-0001. Approval gives the term its permanent address, such as OB_0000001. |
| **Owner key** | A key protected by your Mac. Every decision made with it asks for Touch ID or your password. |
| **Safeguards** | Your signed agreement with the source rights, any quality rules you added, and migration notes. |
| **Release** | A folder with a fixed version. Once made, it never changes. |

**Saving and approving are different.** A saved change is only a draft or a proposal. Releases use only the requirements, questions, design and terms that you accepted or approved. If you change an approved term, releases keep its approved content until you approve the change.

## 2. Before you start

### Try the example first
1. Open OntologyBuilder.
2. Click **Open example** at the top right.
3. Look around. It contains fictional data, separate from your own projects. Opening it again shows the same copy, with your changes.

### Your owner key
In **Overview → Owner key**:

1. If **This Mac's key** shows *none*, click **Create owner key**. You do this once on each Mac. If a key is already there, use it.
2. In each new project, click **Enrol this Mac's key** and confirm with Touch ID or your password.
3. Check that **Match** says *yes — approvals possible*.

Enrol only your own key: the project then accepts only decisions signed with it. To move to another Mac, do the key handover in the terminal (`owner handover-request` on the new Mac, then `owner handover-approve` on the old one) while you still have the old Mac. A backup does not contain the key.

**Before you sign, read what is on the screen.** Signing does not check whether your content is correct.

## 3. The screens

| Screen | What you do there |
|---|---|
| **Overview** | Create or open a project, see its progress, manage the owner key, and build a release. |
| **Requirements** | Write and accept the ORSD and the competency questions. |
| **Sources** | Register documents and web pages, see which ones changed or are missing, and import vocabularies. |
| **Design** | Write, compare and approve the ontology's design. |
| **Build / Review** | Add, edit, review and approve terms. See the graph, the tree and the pending changes. Use review workbooks. |
| **Runs** | Ask a model to propose terms (optional). |
| **Quality** | Sign the safeguards and read the results of the checks. |
| **Publish** | Set the next version, enter the licence and creators, build a release, open its documentation, and publish it to a folder or a local Git repository. |
| **Settings** | Language, model providers, backup and restore. |

## 4. Create an ontology

This small example links equipment to the team responsible for it. Copy it as it is to learn, or replace it with your own subject. The steps are in the order that avoids going back.

**Before you begin**, save this text in a file named `equipment-policy.md`, in a folder where it can stay:

```markdown
# Equipment policy

Every piece of equipment has one team that is responsible for it.

A team is a group of people who work together.

A printer is a piece of equipment.
```

### Step 1. Create the project
1. In **Overview**, click **New project…**
2. Enter a **Project name** (here, `Equipment`) and a **Base address (IRI)** (here, `https://example.org/equipment/`).
   - It starts with `http://` or `https://` and ends with `/` or `#`.
   - **You cannot change it in the app later.** For real work, use an address that you control. `example.org` is only for learning.
3. Click **Choose the folder and create…** and choose a new or empty folder. Avoid Downloads, and folders synchronised with iCloud or another service.
4. In **Owner key**, click **Enrol this Mac's key** ([section 2](#your-owner-key)).

### Step 2. Write and accept the requirements
In **Requirements**, fill in **Requirements specification (ORSD)**, in English and French:

1. **Decision to support**: `Know which team to call about a piece of equipment.` / `Savoir quelle équipe appeler pour un équipement.`
2. **Consumer id**: `CONS-001`. **Consumer name**: `Service desk` / `Centre de services`. Enter these before you add a use case. Keep **Languages** as `en, fr`.
3. Under **Use cases**, click **Add**. The **Id** is `UC-001` and the **Rank** is `1`.
   - **Use case text**: `Find the team responsible for a piece of equipment.` / `Trouver l'équipe responsable d'un équipement.`
   - **Requirements (ids)**: `R-001`. **Competency questions (ids)**: `CQ-001`.
4. Under **Requirements**, click **Add**. The **Id** is `R-001`. Keep **Priority** as `must`.
   - **Acceptance**: `test:CQ-001`
   - **Requirement text**: `Link each piece of equipment to its responsible team.` / `Relier chaque équipement à son équipe responsable.`
5. Click **Save the ORSD draft**. Under **Findings**, correct anything that is missing.
6. Under **ORSD revisions**, click **Accept revision 1** and confirm.

**Accept the ORSD before you write the design.** The design must be built on the accepted revision.

### Step 3. Write and approve the design
In **Design → First design**, enter the **Title**: `Equipment and teams` / `Équipements et équipes`. Then replace the three JSON boxes.

**Sections (JSON object)**

<!-- example: sections -->
```json
{
  "purpose_and_scope": {
    "en": "Link equipment to the responsible team.",
    "fr": "Relier l'équipement à l'équipe responsable."
  },
  "conceptual_model": {
    "glossary": [
      {"name": "Equipment", "en": "A device used at work.", "fr": "Un appareil utilisé au travail."},
      {"name": "Team", "en": "People who work together.", "fr": "Des personnes qui travaillent ensemble."}
    ]
  },
  "formal_design": {
    "signatures": [
      {"name": "Equipment", "kind": "class"},
      {"name": "Team", "kind": "class"},
      {"name": "hasResponsibleTeam", "kind": "object_property", "domain": "Equipment", "range": "Team"}
    ]
  },
  "reuse_and_alignment": {"en": "No external vocabulary.", "fr": "Aucun vocabulaire externe."},
  "evidence_and_review": {"en": "Use the equipment policy.", "fr": "Utiliser la politique sur l'équipement."},
  "constraint_and_query_catalog": [{"cq": "CQ-001", "answer": "the responsible team"}],
  "publication_and_maintenance": {"en": "Local releases.", "fr": "Versions locales."}
}
```

**Decisions (JSON array)**: each decision needs a text in English and French.

<!-- example: decisions -->
```json
[
  {
    "id": "DEC-001",
    "text": {
      "en": "Use one directed property from equipment to team.",
      "fr": "Utiliser une propriété orientée de l'équipement vers l'équipe."
    }
  }
]
```

**Trace (JSON array)**: links each requirement to a decision and a question.

<!-- example: trace -->
```json
[{"requirement": "R-001", "decision": "DEC-001", "cq": "CQ-001"}]
```

Click **Save the first design**. Read the rendered document, then click **Approve design (Touch ID)**.

JSON needs straight double quotes and no comma after the last item. The design guides your work, but **the app does not check that your terms match it**. Compare them yourself before you approve the terms.

### Step 4. Register the sources
In **Sources → Register sources**, **choose the options first, then add the source**:

1. Set **Rights**, **Authority** and, if needed, **Confidential**. For the example, choose *reusable* and *internal*, and leave **Confidential** unticked.
2. Click **Add file…**, **Add folder…**, or enter a **URL** and click **Add URL**. For the example, add `equipment-policy.md`.
3. Read **Last registration** and **Source report**.

| Rights | Text kept in the project | Text shown in the app and internal workbooks | May be sent to |
|---|---|---|---|
| **reusable** | yes | yes | local and cloud models |
| **quote-limited** | yes | yes | local and cloud models |
| **identifiers-only** | yes | no | local models only |
| **private** | yes | no | local models only |
| **unknown** (default) | no | no | no model |

- **Confidential** text is never shown in term lists or workbooks, and never sent to a cloud model. With *unknown* rights, it is not sent to any model.
- Only text from *reusable* sources that are not confidential may appear in a release. Check that you have the right to use each source: choosing an option does not give you that right.
- **You cannot change the rights of a registered source in the app**, so choose carefully. You can correct its authority: click it in the table.
- Files are read where they are and never changed. If a file is moved, changed or deleted, the app reports it as *changed or missing*. If you move a file, add it again and click **Confirm move to keep …** to keep its ID.
- Supported files: Markdown, text, HTML, Word (`.docx`), PDF, CSV and Excel (`.xlsx`), up to 50 MB. Scanned PDF pages are read with OCR. Check the text it finds.
- **Lead only (do not fetch)** only records a web address. A lead cannot be used as evidence.

### Step 5. Add the terms
In **Build / Review**, click **Add a term…** Add these terms **in this order**. In a new project, they become P-0001, P-0002 and P-0003; check the IDs in the list, because Step 6 uses them. Choose *supports* for each passage.

| | P-0001 | P-0002 | P-0003 |
|---|---|---|---|
| **Type** | Class | Class | Property |
| **Short name** | `Equipment` | `Team` | `hasResponsibleTeam` |
| **Label** EN / FR | `equipment` / `équipement` | `team` / `équipe` | `has responsible team` / `a pour équipe responsable` |
| **Definition** EN / FR | `A device used at work.` / `Un appareil utilisé au travail.` | `A group of people who work together.` / `Un groupe de personnes qui travaillent ensemble.` | `Links a piece of equipment to the team responsible for it.` / `Relie un équipement à l'équipe qui en est responsable.` |
| **Starts from (domain)** / **Leads to (range)** | — | — | `P-0001 Equipment` / `P-0002 Team` |
| **Evidence** (SRC-001) | Every piece of equipment… | A team is… | Every piece of equipment… |

For each term, fill in the fields, choose the source under **Evidence**, click **Choose** next to the passage, then click **Add this term**.

- A property goes **from** its domain **to** its range. Here: *Equipment → hasResponsibleTeam → Team*. Check the direction.
- **Broader term (parent)** makes a class more specific. For example, *Printer* can have *Equipment* as its parent.
- Choose names and types carefully: the app cannot change them later. You can change the links with **Change links…** ([Change a name, type or link](#change-a-name-type-or-link)).
- The lists also show the terms of any [imported vocabulary](#import-a-vocabulary), after the terms of the project.

### Step 6. Write and accept the competency question
In **Requirements → Competency questions**, click **New question**. The new question is `CQ-001`.

1. **Question**: `Which team is responsible for printer 1?` / `Quelle équipe est responsable de l'imprimante 1 ?`
2. **Use cases (ids)**: `UC-001`. **Requirements (ids)**: `R-001`.
3. **SPARQL query**:

<!-- example: query -->
```sparql
PREFIX ex: <https://example.org/fixture/>
SELECT ?team WHERE {
  ex:printer1 {{hasResponsibleTeam}} ?team .
}
```

4. **Oracle**: choose **Kind** `rows`, and enter `team` in **Columns (comma-separated)**. This is the query's `?team`, without the `?`. Leave **Ordered** unticked.
5. **Scenarios (JSON array)**: one test with an answer, and one without.

<!-- example: scenarios -->
```json
[
  {"id": "has-team", "fixture": "has-team.ttl",
   "expect": {"rows": [["https://example.org/fixture/support"]]}},
  {"id": "no-team", "fixture": "no-team.ttl",
   "expect": {"rows": []}}
]
```

6. **Bindings (JSON object)**: these connect the names in `{{…}}` to your proposals. **Use the IDs shown in your project.**

<!-- example: bindings -->
```json
{"Equipment": "P-0001", "Team": "P-0002", "hasResponsibleTeam": "P-0003"}
```

7. Click **Add fixture** twice. Use exactly these file names and contents:

`has-team.ttl`

<!-- example: has-team.ttl -->
```turtle
@prefix ex: <https://example.org/fixture/> .

ex:printer1 a {{Equipment}} ;
    {{hasResponsibleTeam}} ex:support .
ex:support a {{Team}} .
```

`no-team.ttl`

<!-- example: no-team.ttl -->
```turtle
@prefix ex: <https://example.org/fixture/> .

ex:printer1 a {{Equipment}} .
ex:support a {{Team}} .
```

8. Click **Save the draft of CQ-001**, then **Accept revision 1**.

The names in `{{…}}` are replaced by the terms' permanent addresses after approval. Use the same names in the query, the fixtures and the bindings. Fixtures are fictional test data; they do not become part of the ontology, but each release contains them, so never put private data in them.

A question without scenarios tests nothing, even though it passes. Give each question at least one test with an answer and one without. For other kinds of answers, use `ask` with `{"boolean": true}`, or `count` with `{"count": 3}` in `expect`. For `count`, enter the query's result column in **Columns (comma-separated)**.

### Step 7. Approve the terms
1. In **Build / Review**, click each term and check its labels, definitions, evidence and links. Look at **Graph** and **Tree** too.
2. At the bottom of **Inbox**, read the whole **Review: terms/core** list. Solve any problems listed there.
3. Click **Approve group (Touch ID)**.

**This approves every pending term in the list.** You cannot approve only some of them. To leave out a proposal that was never approved, use **Reject…** before you approve the group. Rejecting is a signed decision that needs a reason, and the rejected name cannot be used for another term. If an approved term has a pending change, use the steps in [Cancel a pending change](#cancel-a-pending-change). Approval creates permanent addresses that are never reused.

### Step 8. Add the publication details and sign the safeguards
1. In **Publish → Publication metadata**, choose a **Licence** and add at least one name under **Creators**. Enter the **Title** in English and French. Click **Save**. Choose a licence that your sources allow.
2. In **Quality → Safeguards**, check each source, its content and its rights, then click **Sign all (one signature)**. Do this after adding your sources: each source you add, and each change to a source's content or rights, needs a new signature.

### Step 9. Build the first release
1. In **Overview** or **Publish**, click **Build, check, release**. Stay on this screen until it ends.
2. The four steps are **build**, **check**, **release** and **verify**. A step marked `failed` shows why under the buttons; for a failed check, open **Quality**.
3. When it finishes, check that **Verification** says *ok*. In **Publish**, open **Open docs (EN)** and **Open docs (FR)**.

The first release is **0.1.0**. It is in the project's `releases/0.1.0` folder, with the ontology in four formats (Turtle, RDF/XML, JSON-LD and N-Triples), the bilingual documentation, the test questions and answers, and the signed decisions. Nothing has been sent anywhere.

## 5. Propose terms with a model (optional)

A model only **proposes** terms. You still check, correct and approve them. You can skip this step and add every term by hand.

1. In **Settings → Providers**, choose the model and click **Save**. **Probe** contacts the provider. For **Ollama**, **LM Studio** or **oMLX**, start that program on your Mac first.
2. In **Runs**, choose the **Provider** and **Model**, then click **Plan**. Nothing is sent to a model yet.
3. Read the plan: the number of passages, the passages withheld and why, the data classes and the price. A cloud run needs a budget: enter it in **Budget US$ (required)** before you click **Plan**.
4. Click **Run**. For a cloud model, the button is **Run (needs owner signature)**: **the run is paid, and source text leaves your Mac.** First sign the safeguards in **Quality**. Then check the provider, model, passages and budget before you sign. Signing starts the run.
5. Read the run's result and failures, then open **Build / Review**. Correct or reject weak, duplicate or badly linked proposals before you approve the group.

- The budget is the owner's signed limit, but check the provider's own billing too.
- **Recorded (hand-authored replay, no model)** is only for the example.
- **Cancel run** stops after the current passage. A run that you cancelled or that reached its budget can be resumed with **Resume**, if its plan has not changed.
- Cloud keys are stored in the macOS Keychain. Enter them yourself in the terminal ([section 10](#10-the-terminal-for-what-the-app-cannot-do)), never in the app. The app's message mentions `.venv/bin/obai`, which the installed app does not have: use the `"$OBAI"` command from section 10 instead.

## 6. Update an ontology

Releases never change. **Each update needs a new version.** Use this order every time.

### The steps for every update
1. **Back up the project** ([section 9](#9-back-up-restore-and-stay-safe)).
2. **Set the next version before you approve anything.** New terms record the version that is set when you approve them. In **Publish → Next release version**, enter the new version, for example `0.1.1`, and click **Set the version**. The app suggests one when the current version is already released: replace it if the table below says so. The version cannot change during a run or a build.
   - **Before version 0.1.87:** quit OntologyBuilder, run the `version set` command in [section 10](#10-the-terminal-for-what-the-app-cannot-do), then open the app and the project again.
3. **Make the changes** (sections below).
4. **Compare:** in **Build / Review**, open **Pending changes**. After a first release, you can also use **Compare with the latest release**. Open the changed terms, and compare their revisions with **Compare** under **Revision diff**.
5. **Accept or approve** each changed requirement, question, design or group of terms.
6. If the sources, their rights, the quality rules or the migration notes changed, **sign the safeguards** again.
7. Click **Build, check, release**, then check **Verification** and **Compatibility** in **Publish**.

| Compatibility | Meaning | Suggested version after 0.1.0 |
|---|---|---|
| **none** | No change in the ontology that the report sees. | `0.1.1` |
| **editorial** | Wording or similar information, for example a label or definition. | `0.1.1` |
| **additive** | New terms, with no breaking change. | `0.2.0` |
| **breaking** | A released term's logical meaning or a tested answer changed, or a released term disappeared. Also needs a [migration note](#a-breaking-change). | `1.0.0` |

The suggested versions are a convention. The app only requires three numbers, such as `0.2.0`, and a version higher than every release. The compatibility report appears only when you build, so plan the version from the change. If you chose too low a version and the release has not been made, set a higher one before you build again.

### Change a label or a definition
1. In **Build / Review**, click the term. Change its labels or definitions in **both** languages, then click **Save as new revision**.
2. If the term was approved, its status becomes *changed after approval*. Its permanent address does not change.
3. Check the whole group, then click **Approve group (Touch ID)**.

Keep the same meaning. If a definition now means something else, add a new term instead of changing the old one, because people may already use its address. The compatibility report sees the new text only as *editorial*, so it cannot warn you.

### Cancel a pending change
You cannot reject a pending change to an approved term: **Reject…** works only for proposals that were never approved. You can keep the change pending, and releases will still use the approved content. But **Approve group** approves every change in the list. To cancel a wording change, copy the earlier text from **Revision diff**, save it as a new revision, then approve that revision. Check that it is exactly the same as the approved content.

### Add a term
1. Use **Add a term…** as in [Step 5](#step-5-add-the-terms). For example, add `Printer` with `Equipment` as its broader term.
2. If the new term must answer a question, update or add that question too.
3. Approve the group.

### Add evidence
Click the term, then **Add evidence…** Choose the passages and say what each one does (*supports*, *contradicts* or *context*), then click **Add the chosen passages**. If the term was approved, approve the group again. The app has no button to remove evidence.

### Change a name, type or link
**To change a link:** in **Build / Review**, click the term, then **Change links…** Choose its **Broader term (parent)** and, for a property, where it **starts from (domain)** and **leads to (range)**. Choose *None* to remove a link. Click **Save as new revision**, then approve the group.

- You can choose a term of the project or of an [imported vocabulary](#import-a-vocabulary). A linked term of the project must be approved before this one, or at the same time.
- The app refuses a link of the wrong type, and a hierarchy that would loop.
- If a saved link is no longer possible, the window names it. It is removed when you save, unless you choose another one.
- **On a released term, changing or removing a link is breaking.** Follow [A breaking change](#a-breaking-change).

**The app cannot change a short name or a type.** Choose the case that applies:

- **The term was never approved:** reject it with a reason, then add a new one. A rejected name stays in use, so the new term needs another name. Check the links and bindings that used the old proposal. **Split…** can replace a proposal with several new ones, but it keeps the same links and evidence.
- **The term is approved:** its name, type and address are part of what people may use. Do not try to force a change. Add a new term, which gets a new address, then [retire the old one](#retire-a-term) with the new one as its replacement. **Do this only with version 0.1.86 or later.**

**If a link is listed as a problem,** use **Change links…** next to it. Use **Remove this link** only if the term is still correct without the link. Versions before 0.1.90 have only **Remove this link**.

### Retire a term
**Use version 0.1.86 or later** (shown at the top of the window). In 0.1.85 and earlier, QA-SHACL-01 expects every term to be *approved*, so a deprecated term makes every later release fail, with or without a replacement.

**A signed deprecation cannot be undone.** The term stays in the ontology with the same address, marked as deprecated.

1. If another term replaces it, add and approve that term first.
2. Set the next version now (see [The steps for every update](#the-steps-for-every-update)). The deprecation records the version that is set when you sign it.
3. In **Build / Review**, click the approved term and click **Deprecate…** Choose a **Replacement (optional)**. Fill in **Note for consumers**: it is published with the term and can never be changed. Do not put in it a path on your Mac or the address of a web page that is, or may later be, one of your sources: this can block every later release. Then sign.
4. Build the project and check it. A check of a build made before the deprecation fails. QA-SHACL-01 must pass: it compares the term's status, note and replacement with what you signed.
5. Change the questions and scenarios that should use the new term, and accept them again.

A deprecation is an editorial change, so it needs no migration note by itself.

**If you deprecated a term with an older version:** your older releases are unchanged. Keep the project and its backups as they are, and do not edit its files to remove the decision: that would break the signed history. With version 0.1.86 or later, you can build and release again.

### Import a vocabulary
Do this to link your terms to the terms of another ontology (version 0.1.90 or later).

1. **Check its licence.** A copy of the vocabulary is included in your releases.
2. Get it as one **Turtle file (`.ttl`)** that declares one ontology, with a full address. A file with relative addresses needs its own `@base`. The app downloads nothing, not even the vocabularies that this one imports.
3. In **Sources → Pinned imports and baselines**, click **Import a vocabulary…** Enter a **Short ID**, its **Version** and its **Licence**. Click **Choose the file…**
4. **Save and approve a new design revision**, even if its text did not change: each design revision records the imported vocabularies. In **Design**, click **Save as new draft revision**, then approve it. Until then, the build stops, and **Sources** lists the problem.
5. Choose its terms in **Add a term…** or **Change links…**

To use a newer file, import it with the same ID and tick **Replace the import that has this ID**. Then approve a new design revision again, and check the links: the new file may not have the same terms. This can be a [breaking change](#a-breaking-change).

Its address must not overlap your project's base address. If the app warns that it names blank nodes (`_:name`) as another import does, rename them in one of the files first if you can: the checks could otherwise take them as the same node. To extend an existing ontology with its own tests (a *baseline*), use the terminal. This guide does not cover it.

### Change the requirements
1. In **Requirements**, change the ORSD, click **Save the ORSD draft**, check **Findings**, and click **Accept revision …** for the new revision.
2. In **Design**, view the latest design. Update it if needed, then click **Save as new draft revision**. **Do this even if its text did not change**, because the design must be built on the newly accepted ORSD.
3. Use **Compare revisions** to check the changes, then approve the new design revision.
4. Update and accept any questions affected, and change the terms if needed.

Until you accept the new ORSD revision, releases keep using the previous one. If you accept it but do not approve a design built on it, QA-REQ-01 blocks the release.

### Change only the design
In **Design**, click **View** for the revision you want to start from. Edit the copy, then click **Save as new draft revision**. Compare the revisions and approve the new one. A section removed from the JSON is also removed from the new revision.

If there is a newer ORSD draft, accept it first or wait to change the design. A new design revision uses the latest ORSD, even if it is still a draft, and cannot be approved until you accept that ORSD.

### Change a competency question
1. In **Requirements → Competency questions**, click **Edit** for the question.
2. Change its query, expected answers, bindings or fixtures. **Do not change an expected answer just to make a check pass**: first find out whether the question, the test data or the ontology is wrong.
3. Save the draft, then accept the new revision.

Checks keep using the last accepted revision. A new question that has never been accepted blocks every release (QA-REQ-01), and the app has no button to delete it. Finish and accept it, or wait to create it until you are ready. When a new release is built, the questions and fixtures from the previous release are also tested again. A changed answer is *breaking*.

### Update a source
1. **If a file changed at the same location:** in **Register sources**, choose **the rights, authority and confidential setting that should apply to the new revision**, then add the same file again. **The app does not copy the old settings.** If you leave *unknown* selected, the new revision gets *unknown* rights.
2. **For a web page:** choose the same settings, enter the same URL and click **Add URL** again.
3. Read **Last registration**, which lists the proposals that use the older revision. Also read **Stale evidence** in **Source report**. Open those terms and compare the old and new passages. Add evidence from the new revision where it is still correct, then approve the changed terms.
4. Sign the safeguards again.

**Old evidence does not block a release.** A successful release does not mean that the terms still match the new source: check them yourself. If the content has not changed, adding it again does not change its rights.

If a question was created with *required sources* in the terminal, a changed or missing source can block it. Register the new revision first. The app cannot add that requirement to a new question.

### A breaking change
Avoid these changes if you can. They can affect everyone who uses the ontology. If one is really needed:

1. Set an appropriate version, for example `1.0.0`, as described in [The steps for every update](#the-steps-for-every-update). Make and approve the change.
2. Click **Build, check, release**. If the app says that there are *breaking changes*, it names the migration note it needs, for example `docs/migrations/1.0.0.md`.
3. Quit the app. In the project folder, create that file, and the `docs/migrations` folders if they do not exist. Explain what changed, who is affected and what they must do. **This note is included in the release, so leave out private information.**
4. Run `reconcile` in the terminal ([section 10](#10-the-terminal-for-what-the-app-cannot-do)). **Accept only if the list contains exactly your expected changes.** Then run `reconcile --accept`.
5. Open the project in the app. In **Quality → Safeguards**, check that the note is listed and sign. Then build again.

Do not edit other project files by hand. `reconcile --accept` records changes made outside the app, but it does not approve them. Changing a signed file can break your signed decisions.

## 7. Review with other people

In **Build / Review**, open a term to add a named comment, grade, recommendation or request for changes. **These notes are not signed, and the names are not verified.** A reviewer's recommendation is not an approval.

To send the terms to someone else:

1. Open **Workbooks** and choose *internal* or *external*.
   - **Internal** can contain text from your sources. Share it only with people who are allowed to see that text.
   - **External** quotes only passages that may be both shown and redistributed. It still contains your proposals, so check it before you share it.
2. Click **Export…** and send the file yourself.
3. In the workbook, the reviewer fills in only the `action`, `new_…`, `grade`, `comment` and `reviewer` columns. A name is needed in `reviewer`. The actions are `approve`, `reject`, `request changes`, `comment` and `edit`. Other columns must not change.
4. Click **Import…** and read each result. Only *valid* rows can be applied. A *stale* row is about an older revision.
5. Click **Apply valid rows…**, choose the rows, check them and sign. This can change text or reject proposals. An `approve` row only adds a recommendation: you must still approve the group yourself.

**Merge…** combines similar proposals of the same type and keeps all their evidence. Tick at least two proposals. Every proposal except the one you keep must never have been approved. Update any links or bindings that use a replaced proposal. **Split…** works only for a proposal that was never approved. Check each new term's links and evidence.

## 8. Publish and share a release

A release on your Mac is not published yet. This version can publish only to **a folder or a local Git repository**. It prepares files for GitHub, Zenodo and w3id, but does not send them.

1. In **Publish → Publication**, choose the release and click **Prepare publication**.
2. If the app finds text that must not be published, it stops and lists it. Correct the cause. Also review the files yourself: this scan may not find everything.
3. Check the files, the **Withheld files** and the release number. Then choose **Publish to a folder…** or **Push to a local Git repository…** For Git, you can tick **Create tag** first: it adds a tag with the version, for example `v0.1.0`.
4. Choose the destination, check the request and sign. Published versions are never replaced. A folder gets `<version>/`, `latest/` and an `.htaccess` file. Do not choose a folder that already has an `.htaccess` file made by another program.
5. Check that the result is *externally verified*. Use **Verify the last folder published** or **Verify a folder…** to check a folder again.

If the destination folder synchronises with a website or an online service, publishing there can put the files online. If one destination fails, read its receipts. Use **Retry** only after you have solved the problem. Sharing these files with other people, or uploading them yourself, is a separate decision.

To test the base address for real use, publish with a web server that you control. Creating a release does not make its address work on the web.

## 9. Back up, restore and stay safe

### Back up
1. Wait until no run or build is in progress, and save your work.
2. In **Settings → Backup and restore**, click **Back up…**, read the warning, and choose a place outside the project folder.
3. Check that the app shows **Backup written** and that the `.zip` file is there.

**Include private material** adds private project files, including allowed source text and run data. Leave it off if you plan to share the backup, but remember that even a normal backup contains project content, settings, and notes. **A normal backup is not a public version of your project.** Share a prepared release instead.

A backup does not include the original source files, your owner key or your cloud keys. Back up your source files separately. **Avoid the Downloads folder:** backups there failed on one Mac, for a reason that is not known. Since version 0.1.94, the app warns you first; if you continue anyway, check that the file is there. If saving fails anywhere, use a new file name or another folder, and write down the exact error.

### Restore
Click **Restore…**, choose a backup that you made, and choose a **new, empty folder**. Then click **Open the restored project**. The original project is not replaced. Check its revision, releases and any event log problem. Check in **Sources** that the original source files are available.

Continue working in only one copy. Two copies of the same project can make different decisions, and these cannot be combined automatically.

### Stay safe
- Open only projects and backups that you made. A project prepared by someone else could make the app read other files on your Mac.
- Use a project in only one place at a time: not in two windows, and not in the app and the terminal. Quit the app before you use the terminal on the project.
- During a run or a build, do not change screen, refresh, save changes, make a backup or review outside changes.
- If the app says that **files were edited outside OntologyBuilder**, click **Review and accept**. Accept only changes you recognise. If you do not know where a change came from, do not accept it: close the window and check your files and backups first.
- Saving a draft and signing a decision are separate steps. Unsaved changes are lost if you open another project or quit the app.

## 10. The terminal, for what the app cannot do

The installed app includes a command-line tool. Quit OntologyBuilder first. In the Terminal app, enter these two lines. **Replace the second path with your project's path.** Keep the quotes, especially if the path contains spaces:

```bash
OBAI="/Applications/OntologyBuilder.app/Contents/Resources/obai-engine/obai-engine"
PROJECT="/path/to/your/project"
```

To find the path, look at **Folder** in **Overview → Project** before you quit, or drag the project folder into the Terminal window. If you drag it, do not add another set of quotes. You must enter both lines again in each new Terminal window. First check that this is the right project:

```bash
"$OBAI" --project "$PROJECT" version show
```

| To do this | Command |
|---|---|
| Set the next version (or use **Publish**, from version 0.1.87) | `"$OBAI" --project "$PROJECT" version set 0.1.1` |
| Show changes made outside the app | `"$OBAI" --project "$PROJECT" reconcile` |
| Accept exactly those changes, after reading them | `"$OBAI" --project "$PROJECT" reconcile --accept` |
| List imported vocabularies | `"$OBAI" --project "$PROJECT" import list` |
| Import a vocabulary (or use **Sources**, from version 0.1.90) | `"$OBAI" --project "$PROJECT" import add "/path/to/file.ttl" --id ID --version VERSION --license LICENCE` |
| Allow each reasoner check more time, for example 300 seconds | `"$OBAI" --project "$PROJECT" reasoner-timeout set 300` |
| Check whether cloud keys are stored, without showing them | `"$OBAI" secrets status` |
| Enter a cloud key yourself | `"$OBAI" secrets set anthropic` (or `openai`, `google` or `omlx`) |

Run only a command you understand. `version set` does not create a release. Never put an API key in the command: `secrets set` asks for it securely.

**Imported vocabularies:** see [Import a vocabulary](#import-a-vocabulary). In the terminal, an import with an existing ID replaces it without asking.

## 11. Solve problems

| What you see | What to do |
|---|---|
| An Approve or Accept button is not available. | Check **Match** in **Owner key**. For terms, also solve the problems listed in the group. Never create another key just to get past a mismatch. |
| *save an ORSD before submitting a design* | Save the ORSD, accept it, then save the design again. |
| *the design must build on the owner-accepted ORSD revision* | If the design was saved on the ORSD draft you want to use, accept that draft. Otherwise, save a new design revision after accepting the right ORSD. |
| *approve a design revision before approving terms* | Approve the latest design. |
| *This group cannot be approved yet* | Use the buttons next to the listed problems. Write missing text in both languages, and add evidence. Correct any other problem before approving. |
| **draft_stub** for a question | A binding has no approved term. Check its proposal ID, approve the right term, or correct the binding and accept the new question revision. |
| A question has *failed* or *error*. | Compare the rows with the expected answer. Check the query, fixtures, column names, bindings and the direction of properties. |
| **QA-REQ-01** | Accept the ORSD and every question. Approve a design built on the accepted ORSD. |
| **QA-SHACL-01**, with a deprecated term | In version 0.1.85 and earlier, no other release can be made after a deprecation: use 0.1.86 or later. In newer versions, build the project again first. See [Retire a term](#retire-a-term). Other QA-SHACL-01 errors have other causes. |
| *choose the ontology's licence and creators* | Click **Go to the metadata form**. Complete it and save. |
| *a release needs your signature first* | Click **Go to the safeguards**, check the changes, then sign. Before version 0.1.87, ignore the "Go to the metadata form" button here, and open **Quality → Safeguards**. |
| *release … already exists with different content* | Click **Go to the next release version**, and set a higher one. Even a pending proposal can change the release. Never delete or edit the old release. |
| *version … is not newer than every existing release* | Choose a higher version. |
| *Read this before you continue* | A warning: read it. **Close** does nothing; **Continue anyway** does what you asked. In the terminal, add `--anyway` to the same command. |
| *a UTF-8 byte order mark (BOM)* | Open the file in a text editor, save it as UTF-8 without a BOM, then import it again. |
| *An imported vocabulary is missing or was changed* | In **Sources**, import the same file again, with the same ID, version and licence. First review any outside change that the app reports. |
| *the project changed during the release* | Nothing was released. Close other programs and agents that use the project, then build again. |
| *locked but not in the approved design* | Save a new design revision and approve it ([Import a vocabulary](#import-a-vocabulary)). |
| **file_error** | The message names the file and the reason. The operation may not have finished, but it may also be saved already: click **Refresh** and check before you try again. If macOS or a security program refused access, choose another folder. If the disk is full, free some space first. |
| *a character that cannot be published* | Often an invisible character from pasted text. Delete the text and type it again. If the message names a term, correct it, then approve it again. |
| *This text is in a language that a release cannot use* | Click **Remove this text**. In the terminal, use codes such as `fr` or `fr-CA`, not `fr_CA`. |
| *… cannot be deprecated, because no release can contain it* | Correct the term, approve it again, then deprecate it. |
| *the note contains a local path, the address of a registered source or restricted text* | Write the note without this text. No release can contain it, even if the source is *reusable*. |
| *It does not match what was recorded* | Read the term. Click **Save it again**, check the new revision, then approve it. |
| **internal_error** | The run or build has ended. Check the project, then try once more. If the error comes back, write down the kind of error that the message gives. |
| *breaking changes … write a consumer migration note* | Follow [A breaking change](#a-breaking-change), or correct the change if it was a mistake. |
| *project file(s) changed outside OntologyBuilder* | Find out why, then review the changes. Do not accept changes you do not recognise. |
| A reasoner check is *inconclusive* or *timed out* | Simplify the model if you can. Or allow more time in the terminal, then build again. |
| *changed or missing* source | Restore the original file if it is the right one. Or register the new file or confirm the move, then check the evidence and sign the safeguards again. |
| A source *needs OCR*, or is *unreadable*, *encrypted* or *too large* | Prepare a readable, unencrypted copy of at most 50 MB, then register it. |
| A model cannot be reached, or a run fails | Start the local program, check its model and address, then click **Probe**. For a cloud service, check your key, account and rights. Check the failure details and the cost before you retry. |
| The app shows old information | Wait for any run or build to end, then click **Refresh**. Save your changes first, because refreshing can lose them. |

**Pitfall warnings** (QA-PITFALL-01) and **ELK warnings** (QA-ELK-01) do not block a release, but read them. A failed, inconclusive or missing result blocks it if the check's severity is **error**. Passing every check does not prove that the ontology is correct, complete or right for your use.

If the problem continues, do not delete or edit project files. Write down the exact error, the app version, the screen and your last action. Remove private information before you share them.

## 12. Keyboard shortcuts

These work in the **Inbox** of **Build / Review**, when you are not typing in a field:

| Key | Action |
|---|---|
| `j` / `↓` | Next proposal |
| `k` / `↑` | Previous proposal |
| `Enter` | Open the proposal |
| `x` | Tick or untick it |
| `c` | Write a comment |
| `e` | Edit its labels and definitions |
| `r` | Reject the ticked proposals shown in the list, or else the proposal with the cursor |
| `?` | Show the shortcuts |

Read the whole rejection list before signing. Keyboard shortcuts do not approve anything.
