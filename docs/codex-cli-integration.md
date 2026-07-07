# Codex CLI Integration

## 목표

OpenAI Codex CLI 세션을 Clawd Tank에 연동한다.
Claude Code처럼 가능한 범위 안에서 Codex 상태를 디바이스에 표시하는 것이 목표다.

---

## 현재 상태 (2026-03-21)

Codex 연동은 이제 **실험용 hooks 경로가 아니라 공식 `notify` 설정**을 사용한다.

### 공식 문서 기준

- 사용자 설정 파일: `~/.codex/config.toml`
- 외부 프로그램 연동 키: `notify = ["cmd", "arg1", ...]`
- 현재 문서화된 notify 이벤트: `agent-turn-complete`
- `codex_hooks` 피처 플래그는 여전히 **under development** 상태라 제품 기능으로 의존하지 않는다.

### 구현된 방식

`~/.codex/config.toml`에 다음 notify 명령을 설치한다:

```toml
notify = ["/Users/<user>/.clawd-tank/clawd-tank-notify", "--codex-notify"]
```

동작 방식:

1. Codex가 턴 완료 시 `agent-turn-complete` notify payload를 보낸다.
2. `clawd-tank-notify --codex-notify <json>`가 이를 받는다.
3. Clawd Tank는 이 이벤트를 Claude Code의 `Stop`과 동일하게 취급한다.
4. 디바이스에는 `"Waiting for input"` 카드가 표시된다.

### 기존 notify 보존

사용자가 이미 Codex `notify`를 쓰고 있었다면:

- 기존 명령은 `~/.clawd-tank/codex-notify-forward.json`에 백업한다.
- Clawd Tank notify 스크립트가 daemon 전송 후 기존 명령에도 같은 raw payload를 다시 전달한다.
- uninstall 시 기존 `notify` 설정을 `config.toml`에 복원한다.

---

## 제한사항

이 방식은 **정식 지원 범위 안에서 가능한 최소 연동**이다.

- 지원 가능: 턴 완료 후 Stop 스타일 알림 (`Waiting for input`)
- 지원 불가: `session_start`, `tool_use`, `TaskStarted` 같은 실시간 작업 상태
- 즉, Claude Code처럼 세션 시작/작업 중/중단을 모두 추적하지는 못한다.

Codex 작업 상태를 더 자세히 표시하려면 별도 대안이 필요하다:

- `~/.codex/sessions/YYYY/MM/DD/*.jsonl` rollout 파일 감시
- 또는 Codex가 추후 stable hook/event API를 공식 제공할 때 그 경로로 전환

---

## 폐기한 접근

다음 경로는 조사했지만 현재 구현에서는 사용하지 않는다:

- `~/.codex/hooks.json`
- `[[hooks.SessionStart]]` / `[[hooks.Stop]]` 같은 실험 hooks 설정
- `codex_hooks` feature flag 기반 연동

이유:

- 공식 문서에 공개된 안정 설정 표면이 아님
- Codex CLI 0.116.0에서 stable 기능이 아님
- 실제 사용자 환경에서 동작 보장이 없음

---

## 관련 파일

| 파일 | 역할 |
|------|------|
| `host/clawd_tank_daemon/protocol.py` | Codex `agent-turn-complete` notify payload를 Stop 스타일 daemon message로 변환 |
| `host/clawd_tank_menubar/hooks.py` | `~/.codex/config.toml`의 `notify` 설치/복원 및 기존 notify 포워딩 상태 관리 |
| `host/clawd_tank_menubar/app.py` | 메뉴바의 "Install Codex Notify" 토글 |
| `host/clawd-tank-notify` | Claude stdin hooks + Codex argv notify 둘 다 처리하는 런처 |

---

## 참고

공식 문서에서 확인한 핵심 포인트:

- Codex config 위치는 `~/.codex/config.toml`
- 외부 연동은 `notify`로 설정
- `notify`는 현재 `agent-turn-complete` 이벤트를 받음
- under development 기능은 production 경로로 쓰지 않음
