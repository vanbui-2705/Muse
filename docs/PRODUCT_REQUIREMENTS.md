# Muse AI — Product requirements (V4 planning baseline)

Architecture authority: `docs/ARCHITECTURE_V4.md`. These functional requirements do not select an application repository as a foundation. The initial platform and channel are planning assumptions until validated.

## Product outcome
A single studio that learns the identity of an owned channel, turns that into a reviewed, versioned `ChannelSkill`, and produces videos on requested topics for human review and publishing. Start with one operator and one owned YouTube Shorts channel; preserve extensibility to multiple channels and other platforms. Market/competitor research and strategy optimization are later upgrades, not prerequisites for the first video.

## Functional scope
| ID | Module | Required behavior | Initial scope |
|---|---|---|---|
| CH-01 | Channels / Channel DNA | Profile, audience, niche, language, voice, visual style, goals, constraints, version history; analyze provided/authorized channel examples | One owned channel; manual import or validated official API |
| CH-02 | Channel Skill | Propose a reusable, declarative video-creation skill from Channel DNA and analyzed examples; inspect/edit/approve/version it and bind each video to a skill version | Required before first generated video |
| RE-01 | Research | Collect permitted public data, competitors, trends, evidence URLs, observation dates, normalized metrics and deduplication | P1 market-research upgrade |
| RE-02 | Opportunity scoring | Explainable score using trend, growth, audience fit, competition, production feasibility; weights versioned; confidence/missing data recorded | P1 market-research upgrade |
| ST-01 | Strategy | Versioned content pillars, audience, formats, cadence, goals and content calendar | P1 strategy/calendar upgrade; basic direction lives in Channel Skill initially |
| CT-01 | Content | Ideas, titles, hooks, script, claims/evidence, storyboard, metadata and revision history | One short-form format; generation consumes approved Channel Skill version |
| PR-01 | Production | Voice, media, captions, music if licensed, versioned VideoManifest/timeline, FFmpeg render, preview and scene retry | One vertical template; local MP4 |
| QA-01 | Review | Technical QA, factual review, rights checks, cost check, approval/rejection and revisions | Manual approval mandatory |
| PU-01 | Publishing | Account authorization, publish status, platform IDs, retry and reconciliation through official APIs; scheduling only if validated | First end-to-end release targets one authorized owned YouTube channel after OAuth/API validation; export remains fallback |
| AN-01 | Analytics | Timestamped snapshots, views, engagement, retention/CTR only if available; missing values not zero | P1 owned-channel performance upgrade; basic publish status in first release |
| LE-01 | Learning | Compare content attributes and outcomes; propose next experiments and strategy revisions | P1 human-reviewed suggestions, not autonomous model training |
| OP-01 | Operations | Job history, progress, retry/cancel, asset library, usage/cost and settings | Local single-user |

## End-to-end user journeys
1. Create/connect owned channel A → provide or authorize example content → analyze its style and audience → propose `ChannelSkill` → edit and approve skill version.
2. Enter a topic for channel A → generate/edit script and storyboard using that skill → approve script → produce assets, voice, subtitles and MP4 → review, revise affected scenes and approve the exact final render/metadata.
3. Publish the approved video to the owned YouTube channel through the validated official API → reconcile platform status and show the resulting link/ID. MP4/metadata export remains available if publishing validation or authorization is blocked; export alone is a prototype gate, not completion of the requested end-to-end journey.
4. P1: research market/competitors → rank opportunities → propose strategy/calendar changes → collect performance snapshots → recommend experiments and skill/strategy revisions for human approval.

## Out of scope for MVP
Full social inbox, enterprise multi-tenancy/RBAC, generic visual workflow editor, multi-platform parity, fully autonomous public posting, local LLM/GPU model serving, billing SaaS, complex timeline editor and distributed infrastructure. Market research, opportunity scoring, performance analytics and learning are P1 upgrades; preserve their requirements without making them prerequisites for the first publish journey.

## Acceptance and quality
- A reproducible vertical 9:16 MP4 from a topic, with audible speech, correctly timed subtitles and traceable source assets; proposed default 1080x1920, configurable.
- Channel analysis shows which example content and observations informed each `ChannelSkill`; the operator edits/approves a version before generation. Every video records the skill version it used.
- Jobs persist through restart; failed steps can retry without duplicating accepted outputs or publishing. UI shows useful error and progress.
- Script approval binds to its script revision. Final approval for publishing binds to the exact content/metadata revision and render hash; relevant edits invalidate the respective approval.
- A successful first end-to-end release confirms one official-API publish to an authorized owned channel and stores/reconciles its platform ID. No public publish occurs without separate explicit authorization for the live action.
- Evidence provenance, media usage rights and costs are inspectable. Sensitive credentials never appear in logs or client responses.
- Analytics explicitly handles unavailable metrics; learning claims are hypotheses, not proof of causality.
- Resource objective: lightweight local operation, one render at a time; 1–3 GB application baseline is a hypothesis excluding OS/browser and heavy rendering, to benchmark rather than guarantee.
