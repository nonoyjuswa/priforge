# priforge: case study

A one-page write-up of the problem, the decisions and the results behind this tool.
It was built while preparing an object-detection dataset for a university thesis.

## The problem

The thesis needed a large labelled dataset of objects such as ID cards, credit cards and
documents. Real photos of these are hard to collect, and not something to upload to a
cloud labelling service. Two steps took far too long by hand:

1. **Making synthetic images.** A whole afternoon in Photoshop for 2 backgrounds x 20-30 images.
2. **Annotating real photos.** A whole night for a few thousand images.

## Who it is for

- **Primary:** me and my thesis teammates.
- **Secondary (a hypothesis I have not tested):** students and small teams building detection
  datasets where real labelled data is scarce or sensitive.

## Goals and results

Measured on our own thesis dataset: one project, one machine, not a benchmark.

| Goal | How I measured it | Result |
|---|---|---|
| Cut the time to make a synthetic set | Setup time plus generation time | About 10-15 min of setup, then 3-5 min for around 1,000 images (before: an afternoon for 40-60 images) |
| Cut the time to label real images | Time to first drafts, and how many drafts needed changes | 1-2 min to draft a batch. After 3-5 retraining rounds (5-10 min each), most drafts needed no changes (before: a whole night) |
| Keep the dataset trustworthy | Orphan image/label files; leakage between splits | `audit` found no orphans in the final train, val and test folders; the splitting scripts keep near-duplicates in one split |

## What I built

- **Injection GUI:** mark a tabletop once, enter its real size, and get thousands of labelled composites.
- **Labelling loop:** train on synthetic images, draft labels for real photos, review, retrain.
- **Audit and splitting tools:** check image/label pairs, then split the data without leakage.

## Key decisions and trade-offs

1. **Real-world sizes instead of "fractions of the table".** The first version placed objects as
   a fraction of the table, which distorted size and shape whenever the table was not square.
   The second version stores the table's real size in cm and places objects on a metric plane,
   so a card looks card-sized and shrinks with distance. *Trade-off:* a few minutes of
   measuring per background.
2. **Drafts plus human review, not full automation.** The model's first labels are not accurate,
   so I review every image and retrain on my corrections. *Trade-off:* review time remains, but
   no silently wrong labels get into the dataset.
3. **Nothing is deleted automatically.** `audit` quarantines orphans instead of deleting them,
   and `convert` removes an original only after the new JPG reopens at the same size.
   *Trade-off:* a few extra steps, in exchange for never losing a file.
4. **Placement adapts to the table.** The number of items comes from the table's real area, and
   an item that cannot be placed is swapped for a smaller one instead of failing the whole image.
5. **Synthetic images stay out of the test set**, and near-duplicates are grouped before
   splitting, so test scores reflect real and public images, not leaked near-copies.
6. **Local-only, Windows-first, simple GUI.** The simplest thing that worked for the thesis, and
   it suits images of IDs and cards. *Trade-off:* not cross-platform yet.

## What did not work or is limited

- A model trained only on synthetic images misses or mis-boxes some real objects.
- The timings come from one dataset and one machine.
- Only tested on Windows.
- The splitting scripts are standalone and not yet part of the `priforge` command.

## What I would do next

- **Reproducible runs:** stable IDs and per-image seeds, so a batch can resume and any single
  image can be regenerated.
- **Traceability:** record which table profile and size settings produced each image.
- **`priforge split`:** bring the splitting scripts into the command.
- **Measure it properly:** compare detector scores for synthetic-only training against
  synthetic plus corrected real images.
- **Test on macOS and Linux.**

---

Repo: https://github.com/nonoyjuswa/priforge