# face-service 测试报告

- 时间：2026-11-14 16:09:22
- 服务地址：http://127.0.0.1:8001
- 结论：全部通过（39 passed / 0 failed）

| # | 用例 | 结果 | 详情 |
|---|------|------|------|
| 1 | GET /health 免 token 返回 200 | PASS | HTTP 200 {"status": "ok", "model": "sface-2021dec"} |
| 2 | healthy body | PASS | {"status": "ok", "model": "sface-2021dec"} |
| 3 | 无 token 访问 /v1/* 返回 401 | PASS | HTTP 401 {"ok": false, "code": "UNAUTHORIZED", "message": "内部令牌缺失或错误"} |
| 4 | 401 code=UNAUTHORIZED | PASS | {"ok": false, "code": "UNAUTHORIZED", "message": "内部令牌缺失或错误"} |
| 5 | enroll lena 200 | PASS | HTTP 200 {"ok": true, "user_id": 1, "quality": 95.4, "face_score": 0.909, "template_version": 1, "bbox": [208, 183, 146, 207]} |
| 6 | enroll user_id=1 | PASS | {"ok": true, "user_id": 1, "quality": 95.4, "face_score": 0.909, "template_version": 1, "bbox": [208, 183, 146, 207]} |
| 7 | template_version=1 | PASS | {"ok": true, "user_id": 1, "quality": 95.4, "face_score": 0.909, "template_version": 1, "bbox": [208, 183, 146, 207]} |
| 8 | quality 在 0-100 | PASS | quality=95.4 |
| 9 | face_score >= 0.6 | PASS | face_score=0.909 |
| 10 | bbox 长度 4 | PASS | bbox=[208, 183, 146, 207] |
| 11 | verify lena 200 | PASS | HTTP 200 {"ok": true, "threshold": 0.363, "margin_min": 0.02, "quality": 95.4, "face_score": 0.909, "bbox": [208, 183, 146, 207], "matched": true, "user_id": 1, "score": 1.0, "margin": 0.637, "mode": "1:N", "candidates": 1, "enrolled": true} |
| 12 | lena matched=true user_id=1 | PASS | {"ok": true, "threshold": 0.363, "margin_min": 0.02, "quality": 95.4, "face_score": 0.909, "bbox": [208, 183, 146, 207], "matched": true, "user_id": 1, "score": 1.0, "margin": 0.637, "mode": "1:N", "candidates": 1, "enrolled": true} |
| 13 | score >= threshold | PASS | {"ok": true, "threshold": 0.363, "margin_min": 0.02, "quality": 95.4, "face_score": 0.909, "bbox": [208, 183, 146, 207], "matched": true, "user_id": 1, "score": 1.0, "margin": 0.637, "mode": "1:N", "candidates": 1, "enrolled": true} |
| 14 | threshold=0.363 | PASS | {"ok": true, "threshold": 0.363, "margin_min": 0.02, "quality": 95.4, "face_score": 0.909, "bbox": [208, 183, 146, 207], "matched": true, "user_id": 1, "score": 1.0, "margin": 0.637, "mode": "1:N", "candidates": 1, "enrolled": true} |
| 15 | verify messi 200 | PASS | HTTP 200 {"ok": true, "threshold": 0.363, "margin_min": 0.02, "quality": 60.7, "face_score": 0.9186, "bbox": [679, 278, 89, 119], "matched": false, "user_id": null, "score": 0.0806, "margin": -0.2824, "mode": "1:N", "candidates": 1, "enrolled": true} |
| 16 | messi matched=false | PASS | {"ok": true, "threshold": 0.363, "margin_min": 0.02, "quality": 60.7, "face_score": 0.9186, "bbox": [679, 278, 89, 119], "matched": false, "user_id": null, "score": 0.0806, "margin": -0.2824, "mode": "1:N", "candidates": 1, "enrolled": true} |
| 17 | 原图 messi 返回 4xx | PASS | HTTP 400 {"ok": false, "code": "LOW_QUALITY", "message": "人脸过小（31x40），宽高需不小于 80 像素"} |
| 18 | 原图 messi code=LOW_QUALITY | PASS | {"ok": false, "code": "LOW_QUALITY", "message": "人脸过小（31x40），宽高需不小于 80 像素"} |
| 19 | enroll messi 200 | PASS | HTTP 200 {"ok": true, "user_id": 2, "quality": 60.7, "face_score": 0.9186, "template_version": 1, "bbox": [679, 278, 89, 119]} |
| 20 | messi template_version=1 | PASS | {"ok": true, "user_id": 2, "quality": 60.7, "face_score": 0.9186, "template_version": 1, "bbox": [679, 278, 89, 119]} |
| 21 | verify messi -> matched user 2 | PASS | {"ok": true, "threshold": 0.363, "margin_min": 0.02, "quality": 60.7, "face_score": 0.9186, "bbox": [679, 278, 89, 119], "matched": true, "user_id": 2, "score": 1.0, "margin": 0.9194, "mode": "1:N", "candidates": 2, "enrolled": true} |
| 22 | verify lena -> 仍匹配 user 1（1:N top1） | PASS | {"ok": true, "threshold": 0.363, "margin_min": 0.02, "quality": 95.4, "face_score": 0.909, "bbox": [208, 183, 146, 207], "matched": true, "user_id": 1, "score": 1.0, "margin": 0.9194, "mode": "1:N", "candidates": 2, "enrolled": true} |
| 23 | 纯色图返回 4xx | PASS | HTTP 400 {"ok": false, "code": "NO_FACE", "message": "未检测到人脸"} |
| 24 | 纯色图 code=NO_FACE | PASS | {"ok": false, "code": "NO_FACE", "message": "未检测到人脸"} |
| 25 | 1:1 verify user_id=2 messi matched | PASS | {"ok": true, "threshold": 0.363, "margin_min": 0.02, "quality": 60.7, "face_score": 0.9186, "bbox": [679, 278, 89, 119], "matched": true, "user_id": 2, "score": 1.0, "margin": 0.637, "mode": "1:1", "candidates": 1, "enrolled": true} |
| 26 | 1:1 verify user_id=2 lena matched=false | PASS | {"ok": true, "threshold": 0.363, "margin_min": 0.02, "quality": 95.4, "face_score": 0.909, "bbox": [208, 183, 146, 207], "matched": false, "user_id": null, "score": 0.0806, "margin": -0.2824, "mode": "1:1", "candidates": 1, "enrolled": true} |
| 27 | status 1 enrolled=true v1 | PASS | {"ok": true, "user_id": 1, "enrolled": true, "template_version": 1, "updated_at": "2026-11-14T08:09:21Z", "created_at": "2026-11-14T08:09:21Z", "quality": 95.4} |
| 28 | delete 1 ok/deleted | PASS | {"ok": true, "user_id": 1, "deleted": true} |
| 29 | status 1 enrolled=false | PASS | {"ok": true, "user_id": 1, "enrolled": false} |
| 30 | verify lena 不返回 4xx（200） | PASS | HTTP 200 {"ok": true, "threshold": 0.363, "margin_min": 0.02, "quality": 95.4, "face_score": 0.909, "bbox": [208, 183, 146, 207], "matched": false, "user_id": null, "score": 0.0806, "margin": -0.2824, "mode": "1:N", "candidates": 1, "enrolled": true} |
| 31 | verify lena matched=false（或误匹配 user 2，记录实际） | PASS | {"ok": true, "threshold": 0.363, "margin_min": 0.02, "quality": 95.4, "face_score": 0.909, "bbox": [208, 183, 146, 207], "matched": false, "user_id": null, "score": 0.0806, "margin": -0.2824, "mode": "1:N", "candidates": 1, "enrolled": true} |
| 32 | 坏字节请求 4xx | PASS | HTTP 400 {"ok": false, "code": "BAD_IMAGE", "message": "图片解码失败：不是有效的图片格式或文件已损坏"} |
| 33 | 坏字节 code=BAD_IMAGE | PASS | {"ok": false, "code": "BAD_IMAGE", "message": "图片解码失败：不是有效的图片格式或文件已损坏"} |
| 34 | re-enroll user2 200 | PASS | {"ok": true, "user_id": 2, "quality": 60.7, "face_score": 0.9186, "template_version": 2, "bbox": [679, 278, 89, 119]} |
| 35 | template_version 自增到 2 | PASS | {"ok": true, "user_id": 2, "quality": 60.7, "face_score": 0.9186, "template_version": 2, "bbox": [679, 278, 89, 119]} |
| 36 | status 2 template_version=2 | PASS | {"ok": true, "user_id": 2, "enrolled": true, "template_version": 2, "updated_at": "2026-11-14T08:09:22Z", "created_at": "2026-11-14T08:09:21Z", "quality": 60.7} |
| 37 | delete 2（在库）deleted=true | PASS | {"ok": true, "user_id": 2, "deleted": true} |
| 38 | delete 1（已在第 10 步删除）deleted=false | PASS | {"ok": true, "user_id": 1, "deleted": false} |
| 39 | delete 不存在模板 deleted=false | PASS | {"ok": true, "user_id": 999, "deleted": false} |
