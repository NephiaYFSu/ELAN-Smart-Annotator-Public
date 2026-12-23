# ELAN Smart Annotator — public edition

A local, human-in-the-loop video annotation toolkit for research and data-labeling workflows. It proposes pedestrian tracks, supports manual review, and exports approved custom labels into ELAN's EAF format.

## Pipeline

1. **Detection:** sample video at approximately 10 frames per second, optionally inside a user-selected region. YOLO proposes pedestrian bounding boxes.
2. **Track association:** predict motion, compare transient coarse color histograms, and use one-to-one global assignment. No facial recognition, persistent appearance database, or cross-video linkage.
3. **Backward refinement:** after a track has three detections, search up to 2.5 seconds of preceding unassigned low-confidence proposals using reverse motion and appearance consistency. Reject ambiguous alternatives. Recover earlier *candidate* timing when evidence exists, not unseen frames.
4. **Review:** preview tracks, adjust interval boundaries, add a missed candidate, merge duplicates, exclude false positives, or supply a custom label. Approve only after verifying the footage.
5. **Export:** write an independent EAF file with one approved interval per tier. Unreviewed intervals reserve empty tiers; the original EAF is never overwritten.

## Windows quick start

- Install Python 3.10+ and download/extract the repository ZIP.
- Run `Start_Windows.bat`. The first run installs dependencies; the first scan may obtain YOLO weights. For offline use, obtain the approved `yolo11n.pt` model beforehand and place it in the application folder. The software processes footage locally.
- Pick a video, select the region or use the full image, and scan. Use the preview and candidate table to review timing and enter your own labels.
- Supply a blank ELAN EAF template with an independent, time-alignable first tier (e.g. T1), then enter the corresponding prefix and choose a new output file. If the template defines a controlled vocabulary, the approved label must be present in it.
- Session files are saved alongside the video; keep them in appropriate local storage.

## Privacy and scope

The repository contains generic source code and synthetic tests only. It does not contain any study-specific codebook, recordings, real annotations, participant information, or model weights. Customize labels locally. The public edition is not a drop-in replacement for any private research protocol.

The coarse appearance descriptor is held in memory during the scan; serialized tracks contain bounding-box coordinates, times and confidence values only. Keep even these outputs private when they derive from real footage. Obtain institutional and participant permissions before applying the tool to research data. The detector's suggestions are not ground truth or an automatic measurement.

## Validation

Run `python -m unittest -v` after installing the dependencies. Synthetic tests verify backward extension, rejection of incompatible and ambiguous proposals, one-to-one assignment, and EAF safety. Actual detection accuracy and GUI operation on Windows have not yet been independently validated. Sampling, occlusions, missed proposals and crossing people can cause timing errors; human correction is required.

Dependencies include Ultralytics YOLO, OpenCV, SciPy, NumPy, Pillow and Tkinter. Check dependency/model licenses and institutional policy.
