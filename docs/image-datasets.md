# Matching image sets for the resizer

Start with a small directory of images you may use and redistribute. Use the
same source images for every resolution and both execution modes. Record the
dataset name, source URL, version, licence and selected split alongside your
paper results. For a public dataset, retain its original image identifiers and
labels; the preparation manifest retains the source relative filenames.

STL-10 is a useful default because its RGB images and labels are public,
established and larger than CIFAR-10 thumbnails. Download it from the
[official Stanford page](https://cs.stanford.edu/~acoates/stl10/), export a
deterministic split into a source directory, and record the dataset citation.
The benchmark does not require STL-10: any replaceable image directory works.
Before running the preparation command, create and activate the repository
environment using the Linux or Windows instructions in [host setup](host-setup.md).

```bash
python scripts/prepare_image_dataset.py datasets/source datasets/prepared \
    --limit 100 --resolutions 160x120,320x240,640x480,1280x720,1920x1080 \
    --policy letterbox
```

The tool recursively selects supported image files in sorted path order, takes
the first `--limit` files, applies EXIF orientation and converts them to RGB. It
prepares that same selection at every size. `letterbox` preserves the image and
adds black borders; `center-crop` fills the frame and crops its centre. Both use
Lanczos resampling. Preparation is a one-time step outside application timing.
The output must be a new directory outside the source directory.

```text
datasets/prepared/
  metadata.json
  manifest.csv
  640x480/
    manifest.csv
    images/000001.png
    images/000002.png
  ...
```

Each manifest records source paths and SHA-256 hashes, prepared paths and hashes,
dimensions, raw RGB bytes and PNG file bytes. Paths in manifests are relative to
the prepared dataset root. `raw_bytes`, plus the half-width/half-height output
bytes, describes the application's DMA payload; PNG file size describes disk
storage and is not the streamed RGB size.

For a payload-size study, generate all sizes once, then copy the complete
prepared directory to the Classic board and remote host. Compare manifests and
hashes to confirm matching data. A replacement dataset only needs a directory
of supported images; rerun preparation with the same resolutions and policy.
Use at least 30 measured frames per size, exclude warmups and report whether
files were preloaded or read and decoded inside the measured loop. Repeated
passes over a small set should record image identifiers and pass numbers.

Upscaling a low-resolution public dataset is suitable for testing byte volume;
it adds no image detail. For later classification accuracy claims, report that
preparation explicitly and retain labels. Images and generated result files
should be stored as a separate versioned research artifact rather than mixed
into the application's source history.
