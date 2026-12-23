# ELAN Smart Annotator

**A privacy-conscious computer vision toolkit that converts unstructured video into reviewable, time-aligned annotation candidates.**

ELAN Smart Annotator is a Python desktop application developed to reduce repetitive work in video-based research and data annotation. Rather than treating model predictions as ground truth, the application combines automated detection and trajectory reconstruction with human quality control, so that raw video can be turned into structured, auditable annotation data.

The project brings together applied computer vision, temporal data processing, interaction design, and research-oriented software engineering in an end-to-end workflow.

[Download the latest source code](https://github.com/NephiaYFSu/ELAN-Smart-Annotator-Public/archive/refs/heads/main.zip) · [View development history](https://github.com/NephiaYFSu/ELAN-Smart-Annotator-Public/commits/main/)

## What it does

| Capability | Implementation |
| --- | --- |
| Video ingestion and region selection | Local video decoding with OpenCV and an adjustable region of interest. |
| Automated pedestrian detection | YOLO bounding-box proposals sampled at approximately 10 frames per second. |
| Multi-object tracking | Robust short-window motion prediction, a bounded appearance memory, and global one-to-one assignment with an explicit unmatched option connect detections across frames. |
| Backward temporal refinement | Once a track becomes sufficiently established, earlier low-confidence proposals are revisited to recover candidate intervals missed during initial detection. |
| Human-in-the-loop annotation | A desktop review interface enables frame stepping, one-click boundary correction, candidate quality summaries, additions, duplicate merging, exclusions and customizable labels. |
| Structured data export | Confirmed intervals are written into an independent ELAN EAF document with validation and protection against overwriting the original. |

## Why backward refinement matters

A detector may only identify a moving object reliably after it is clearly visible. Using that first high-confidence detection as the beginning of a track can therefore introduce systematic timing errors. This toolkit revisits earlier unassigned proposals within a bounded time window, using reverse motion prediction and appearance consistency to recover the earlier portion of the trajectory when supporting evidence exists.

Ambiguous alternatives are rejected rather than forcing a match, including cases where two tracks compete for a recovered proposal. The interface displays how many preceding points were recovered and the largest temporal gap, making uncertain intervals easier to review. Timing estimates remain editable and require human review.

## System architecture

```mermaid
flowchart LR
    A[Local video] --> B[ROI and frame sampling]
    B --> C[YOLO detections]
    C --> D[Temporal association]
    D --> E[Backward refinement]
    E --> F[Candidate tracks]
    F --> G[Human review]
    G --> H[Validated EAF export]
    G --> I[Local session record]
```

| Component | Responsibility |
| --- | --- |
| `scan.py` | Detection, frame sampling and session serialization |
| `tracking.py` | Motion/appearance association and backward refinement |
| `worker.py` | Isolated scanning and preview subprocesses |
| `app.py` | Region selection, playback and candidate review |
| `elan_export.py` | EAF tier construction, controlled-vocabulary validation and safe export |
| `test_toolkit.py` | Deterministic synthetic regression tests |

## Getting started

1. Download and extract the [repository ZIP](https://github.com/NephiaYFSu/ELAN-Smart-Annotator-Public/archive/refs/heads/main.zip).
2. On Windows, install Python 3.10+ and run `Start_Windows.bat`. The first run installs dependencies; the first scan may obtain YOLO weights.
3. For an offline scan, obtain an approved `yolo11n.pt` model beforehand and place it in the application folder. 
4. Choose a local video. Select a region or use the full image and start scanning.
5. Review the proposed intervals, correct their boundaries and apply custom labels. Approve only after inspecting the footage.
6. Select a blank ELAN EAF template with an independent, time-alignable first tier (for example **T1**) and specify its tier prefix. Export to a new file. If the template defines a controlled vocabulary, each approved label must be present in that vocabulary.

For manual setup on an environment with Tkinter available:

```bash
python -m venv .venv
# Activate the virtual environment before installing dependencies.
python -m pip install -r requirements.txt
python app.py
```

## Validation and limitations

Run `python -m unittest -v` after installing the dependencies. The 13 synthetic regression tests verify backward extension, appearance and ambiguity rejection, one-to-one association, low-confidence suppression, occlusion handling, descriptor retirement, timing quality, controlled vocabulary and safe EAF export. No measured real-video accuracy or time-saving percentage is claimed. Actual detector performance, native Windows GUI operation, and suitability for a particular annotation task must be validated on the intended dataset.

## Data handling

Video processing is performed locally. Coarse appearance descriptors are temporary and do not implement facial recognition, cross-video identification, or a persistent appearance database. Serialized tracks contain bounding-box coordinates, times and detector confidence values, together with non-semantic track quality summaries in session rows; keep any real sessions and recordings in authorized local storage.

This public repository contains generic source code and synthetic tests. It does not contain study-specific coding definitions, recordings, real annotations, participant information or model weights. Customize labels locally. Check institutional approval and dependency/model licenses before using the tool.

## Development

The public edition is maintained as an evolving research-engineering project. Changes to the detection, tracking, review, and export pipeline are documented in the repository's commit history.

| Version | Changes |
| --- | --- |
| 0.1 | Local detection, temporal association, backward proposal recovery, human review and EAF export. |
| 0.2 | Bounded recent appearance memory, robust velocity estimation, global unmatched-aware association, conservative joint backward matching, frame-level review controls, quality metadata and expanded tests. |

**Technology stack:** Python · Ultralytics YOLO · OpenCV · SciPy · NumPy · Tkinter · ELAN EAF / XML

---

**中文简介**

一个面向视频研究与结构化标注场景的本地计算机视觉辅助工具。通过自动检测、跨帧轨迹关联和反向时间追踪生成候选数据，支持人工审核、时间边界修正、自定义标签及 ELAN 格式导出，在提高处理效率的同时保留研究人员的判断与质量控制。
