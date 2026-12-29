# Data

The equipment manuals used in this project are third-party copyrighted documents
and are **not** distributed with this repository.

To run the ingestion pipeline, put your own Word / PDF manuals under `data/raw/`
(13 files were used in the original setup, covering Gree / Midea / Daikin / Haier), then run
`python backend/batch_ingest.py`.

`data/processed/` is reserved for intermediate extraction output.
