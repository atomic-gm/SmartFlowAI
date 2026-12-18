from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
IF5K_DIR = ROOT / "datasets" / "Intersection-Flow-5K"
DATASET2_DIR = ROOT / "datasets" / "dataset-2"
COCO_JSON = DATASET2_DIR / "drone-mscoco.json"
OUT_DIR = ROOT / "datasets" / "smartflow_6cls"

# Pemetaan ke 6 kelas murni (nc: 6)
# 0: vehicle, 1: bus, 2: bicycle, 3: engine, 4: truck, 5: tricycle
IF5K_TO_6CLS = {0: 0, 1: 1, 2: 2, 4: 3, 5: 4, 6: 5}  # buang 3 (pedestrian) & 7 (obstacle)
COCO_TO_6CLS = {3: 0, 6: 1, 2: 2, 8: 4}  # car, bus, bicycle, lorry -> truck

SEQ_FOLDERS = {"Drone/0", "Drone/1000", "Drone/2000"}
EXTRA_VAL_FOLDERS = {"Drone/3000", "Drone/3100", "Drone/3200", "Drone/3300"}

STEP = 3            # 1 dari tiap 3 frame drone
VAL_TAIL_RATIO = 0.12  # 12% frame akhir tiap folder 0/1000/2000 masuk val
GAP_FRAMES = 20     # jeda agar frame berdekatan tidak bocor ke val

ENGINE_ID = 3
ENGINE_REPEAT = 3   # ulangi gambar IF5K yang memuat engine (kelas paling langka)
TRICYCLE_ID = 5
TRICYCLE_REPEAT = 1 # ubah ke 2 jika ingin ikut mendorong tricycle (+~27% ukuran epoch)

NAMES_YAML = """nc: 6
names:
  0: vehicle
  1: bus
  2: bicycle
  3: engine
  4: truck
  5: tricycle
"""


def link_or_copy(src: Path, dst: Path) -> None:
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def find_image_for_label(img_dir: Path, stem: str) -> Path | None:
    for ext in (".jpg", ".jpeg", ".png", ".JPG", ".JPEG", ".PNG"):
        candidate = img_dir / f"{stem}{ext}"
        if candidate.exists():
            return candidate
    return None


def prepare_if5k() -> tuple[list[str], dict]:
    train_entries: list[str] = []
    stats = {}

    for split in ("train", "val", "test"):
        img_in = IF5K_DIR / "images" / split
        lbl_in = IF5K_DIR / "labels" / split
        img_out = OUT_DIR / "images" / f"if5k_{split}"
        lbl_out = OUT_DIR / "labels" / f"if5k_{split}"
        img_out.mkdir(parents=True, exist_ok=True)
        lbl_out.mkdir(parents=True, exist_ok=True)

        cls_counts = Counter()
        img_count = 0
        empty_count = 0
        oversampled_engine = 0

        for lbl_path in sorted(lbl_in.glob("*.txt")):
            src_img = find_image_for_label(img_in, lbl_path.stem)
            if src_img is None:
                continue

            new_lines = []
            present_cls = set()
            for line in lbl_path.read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) < 5:
                    continue
                old_cid = int(parts[0])
                if old_cid not in IF5K_TO_6CLS:
                    continue
                new_cid = IF5K_TO_6CLS[old_cid]
                new_lines.append(f"{new_cid} {' '.join(parts[1:5])}")
                cls_counts[new_cid] += 1
                present_cls.add(new_cid)

            dst_img = img_out / src_img.name
            dst_lbl = lbl_out / lbl_path.name
            link_or_copy(src_img, dst_img)
            dst_lbl.write_text("\n".join(new_lines), encoding="utf-8")

            img_count += 1
            if not new_lines:
                empty_count += 1

            if split == "train":
                abs_path = dst_img.resolve().as_posix()
                repeat = 1
                if ENGINE_ID in present_cls:
                    repeat = ENGINE_REPEAT
                    oversampled_engine += 1
                elif TRICYCLE_ID in present_cls:
                    repeat = TRICYCLE_REPEAT
                train_entries.extend([abs_path] * repeat)

        stats[f"if5k_{split}"] = {
            "images": img_count,
            "empty": empty_count,
            "boxes": dict(sorted(cls_counts.items())),
        }
        if split == "train":
            stats["if5k_train"]["oversampled_engine_imgs"] = oversampled_engine

    return train_entries, stats


def prepare_drone() -> tuple[list[str], dict]:
    with COCO_JSON.open("r", encoding="utf-8") as f:
        data = json.load(f)

    anns_by_img = defaultdict(list)
    for ann in data.get("annotations", []):
        if ann.get("iscrowd", 0) == 1:
            continue
        if ann.get("category_id") in COCO_TO_6CLS and len(ann.get("bbox", [])) == 4:
            anns_by_img[ann["image_id"]].append(ann)

    imgs_by_folder = defaultdict(list)
    for img in data.get("images", []):
        rel_name = img["file_name"].replace("\\", "/")
        folder = rel_name.rsplit("/", 1)[0]
        imgs_by_folder[folder].append(img)

    for split in ("drone_train", "drone_val"):
        (OUT_DIR / "images" / split).mkdir(parents=True, exist_ok=True)
        (OUT_DIR / "labels" / split).mkdir(parents=True, exist_ok=True)

    train_entries: list[str] = []
    cls_counts = {"drone_train": Counter(), "drone_val": Counter()}
    img_counts = {"drone_train": 0, "drone_val": 0}
    empty_counts = {"drone_train": 0, "drone_val": 0}

    def save_subset(folder: str, subset: list[dict], split: str) -> None:
        for img in subset[::STEP]:
            rel_name = img["file_name"].replace("\\", "/")
            src = DATASET2_DIR / Path(rel_name)
            if not src.exists():
                continue
            w, h = float(img["width"]), float(img["height"])
            if w <= 0 or h <= 0:
                continue

            out_name = f"{folder.replace('/', '_')}_{src.name}"
            dst_img = OUT_DIR / "images" / split / out_name
            dst_lbl = OUT_DIR / "labels" / split / f"{Path(out_name).stem}.txt"
            link_or_copy(src, dst_img)

            lines = []
            for ann in anns_by_img.get(img["id"], []):
                bx, by, bw, bh = map(float, ann["bbox"])
                x1, y1 = max(0.0, bx), max(0.0, by)
                x2, y2 = min(w, bx + bw), min(h, by + bh)
                if x2 <= x1 or y2 <= y1:
                    continue
                cid = COCO_TO_6CLS[ann["category_id"]]
                cx = ((x1 + x2) / 2.0) / w
                cy = ((y1 + y2) / 2.0) / h
                nw = (x2 - x1) / w
                nh = (y2 - y1) / h
                lines.append(f"{cid} {cx:.6f} {cy:.6f} {nw:.6f} {nh:.6f}")
                cls_counts[split][cid] += 1

            dst_lbl.write_text("\n".join(lines), encoding="utf-8")
            img_counts[split] += 1
            if not lines:
                empty_counts[split] += 1
            if split == "drone_train":
                train_entries.append(dst_img.resolve().as_posix())

    for folder, imgs in sorted(imgs_by_folder.items()):
        imgs_sorted = sorted(imgs, key=lambda x: x["file_name"])
        if folder in SEQ_FOLDERS:
            n = len(imgs_sorted)
            tail = int(n * VAL_TAIL_RATIO)
            train_end = max(0, n - tail - GAP_FRAMES)
            val_start = max(train_end, n - tail)
            save_subset(folder, imgs_sorted[:train_end], "drone_train")
            save_subset(folder, imgs_sorted[val_start:], "drone_val")
        elif folder in EXTRA_VAL_FOLDERS:
            save_subset(folder, imgs_sorted, "drone_val")

    stats = {
        s: {
            "images": img_counts[s],
            "empty": empty_counts[s],
            "boxes": dict(sorted(cls_counts[s].items())),
        }
        for s in ("drone_train", "drone_val")
    }
    return train_entries, stats


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if5k_train, if5k_stats = prepare_if5k()
    drone_train, drone_stats = prepare_drone()

    manifest = OUT_DIR / "train_balanced.txt"
    all_entries = if5k_train + drone_train
    manifest.write_text("\n".join(all_entries), encoding="utf-8")

    base_posix = OUT_DIR.resolve().as_posix()
    (OUT_DIR / "smartflow_6cls.yaml").write_text(
        f"path: {base_posix}\n"
        f"train: {manifest.resolve().as_posix()}\n"
        "val:\n"
        "  - images/if5k_val\n"
        "  - images/drone_val\n"
        "test: images/if5k_test\n\n"
        f"{NAMES_YAML}",
        encoding="utf-8",
    )
    (OUT_DIR / "if5k_6cls.yaml").write_text(
        f"path: {base_posix}\n"
        "train: images/if5k_train\n"
        "val: images/if5k_val\n"
        "test: images/if5k_test\n\n"
        f"{NAMES_YAML}",
        encoding="utf-8",
    )
    (OUT_DIR / "drone_6cls.yaml").write_text(
        f"path: {base_posix}\n"
        "train: images/drone_train\n"
        "val: images/drone_val\n\n"
        f"{NAMES_YAML}",
        encoding="utf-8",
    )

    print("=== Ringkasan Dataset smartflow_6cls ===")
    for k, v in {**if5k_stats, **drone_stats}.items():
        print(f"  {k}: {v}")
    print(f"Total baris train_balanced.txt: {len(all_entries)} (IF5K: {len(if5k_train)}, Drone: {len(drone_train)})")
    if drone_stats["drone_val"]["boxes"].get(1, 0) == 0 or drone_stats["drone_val"]["boxes"].get(2, 0) == 0:
        print("CATATAN: bus (1) atau bicycle (2) belum muncul di ekor folder 0/1000/2000; cek visual tetap disarankan.")


if __name__ == "__main__":
    main()
