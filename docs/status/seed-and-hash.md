# 승인 시드와 파일 해시 (2026-10-01)

- 창원 하반기 규칙 후보 JSON SHA-256: `96cd94001239e19e259dfc8a598ab1a07cb5e1b821038eb3546ef5e47806144f`
- 승인용 원문 `source_sha256`: `923a40c593c481004e881ad415125e9f65fd0651fd76fb1d551b794c20aac0ac`. 이 값은 공고문·신청서식 PDF 두 개를 파일명 순서와 구분자를 포함해 결합한 해시이며 단일 PDF 해시가 아니다.
- 이 JSON의 현재 바이트에는 CRLF와 LF 줄바꿈이 섞여 있다. `.gitattributes`의 경로별 `-text`는 Git의 줄바꿈 변환을 막아 승인된 후보 바이트를 다른 PC에서도 그대로 유지한다. PDF의 기존 `binary` 규칙은 유지한다.

다른 PC에서는 저장소를 clone한 뒤 먼저 후보 파일의 원시 SHA-256과 공고 후보 조회의 `source_sha256`을 위 값과 대조한다. 불일치를 무시하거나 파일을 자동 정규화하지 않는다. 실제 두 사람의 검토 기록과 두 해시가 모두 맞는 경우에만 `backend/scripts/seed_approved.py --records <검토-기록.json> --database <새-DB.sqlite3>`를 실행한다. 기존 DB, 특히 기본 `runtime/g-check.sqlite3`에는 시드를 실행하지 않는다. 시드 스크립트는 내부 승인 API를 검증에 사용하며 그동안에만 `G_CHECK_ENABLE_LOCAL_APPROVAL=1`을 설정하고 종료 시 해제한다. 승인 API를 외부에 공개하지 않는다.

이번 작업에서는 승인 API·기본 DB를 사용하지 않았고, 시드 성공 시험도 실행하지 않았다.
