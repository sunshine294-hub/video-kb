---
name: ingest-videos
description: 노트북에서 받아 온 자막(data/raw, videos.json)을 60초 창으로 만들어 S3에 올리고 Bedrock KB를 동기화한다.
disable-model-invocation: true
---

# /ingest-videos

자막 수집(`fetch_subs.py`)은 노트북에서 먼저 하고, `data/raw/`와 `videos.json`을 이 폴더로 `scp`한 뒤 실행한다.

1. `.env`에서 `S3_BUCKET`, `KB_ID`, `DATA_SOURCE_ID`, `AWS_REGION`을 읽는다. 하나라도 없으면 멈추고 알려 준다.
2. `.venv/bin/python prep.py` 를 실행하고 영상별 창 개수를 보여 준다.
3. `aws s3 sync data/windows s3://$S3_BUCKET/windows/` 를 실행한다. **`--delete`는 절대 붙이지 않는다**(guard-demo 훅이 막는다).
4. `aws bedrock-agent start-ingestion-job --knowledge-base-id $KB_ID --data-source-id $DATA_SOURCE_ID` 로 동기화를 시작하고 `ingestionJobId`를 받는다.
5. `aws bedrock-agent get-ingestion-job ...` 으로 상태가 `COMPLETE` 또는 `FAILED`가 될 때까지 20초 간격으로 확인한다.
6. 끝나면 `statistics`(스캔·색인·실패 문서 수)를 표로 보여 준다. 실패가 있으면 `failureReasons`를 보여 준다.
