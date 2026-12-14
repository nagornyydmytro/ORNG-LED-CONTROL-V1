# AGENTS.md

Коротко для следующего агента. Поведение смотри в коде. `README.md` — вход. `.context/PROJECT_CANON.md` и `docs/IMPLEMENTATION_PLAN.md` — история июля 2026 и не перекрывают более поздний код.

## Границы

- Один локальный движок. Windows-пульт, упакованный релиз и Raspberry исполняют его по-разному, но не являются вторым продуктом.
- Время шоу, принятый BPM и выходной кадр принадлежат разным местам. Часы шоу — `Engine`. Принятый BPM и секция — `BpmService` (`TempoFollower`, `SectionTracker`). Байты наружу — `OutputController.wire_frame`.
- Сцена — каталог `config/scenes/<id>/`. Активная сцена устройства — `runtime.yaml` (`active_scene_id`), не файл сцены. Локация и исполнитель — записи облака. Установка — один paired instance с токеном. Исполнитель — установка, которая реально держит Art-Net для локации.
- Updater helper (`bootstrap/updater_helper.py`, `bootstrap/helper_lib.py`) нарочно живёт вне заменяемого релиза и не импортирует `orng_led`. Не сливать его с приложением.
- Превью каталога не является кадром зала. Каталог Auto — `library.COMPOSITIONS`. Облачный Mix-клип (`mixCatalogClip`, `preset-catalog-2`) — только при совпадении штампа; локальный preview идёт через Engine.
- Face не входит в автоматический рисунок. Бары — одно полотно; зеркало не закон. Ручные удержания в Auto разрешены так, как это делает `AppRuntime`, а не как написано в старых отчётах.
- Движение голов — расширение `audio/head_motion.py`. Не включать его на площадке отдельным действием и не откатывать флаг «для порядка» без отдельного решения.

## Безопасные проверки

Дома и в этом дереве: Mock, output disarmed. Не запускать `ORNG-LED-CONTROL.cmd` и `scripts/venue-start.ps1`: они активируют Art-Net и вооружают выход.

Не делать без отдельного согласования: deploy, `stage`/`apply`, команды света, смену роли устройства, USB-захват, перезапуск площадки, push и правку remote.

Тесты держат копию config во временном корне (`backend/tests/conftest.py`). Не писать в рабочий `config/scenes/orng-bar` и не задавать `ORNG_CONFIG_ROOT` на него.

Переменные, которые вооружают выход, если их выставить: `ORNG_OUTPUT_POLICY=venue_ready|venue|always_arm`, `ORNG_KEEP_OUTPUT_ARMED=1`, `ORNG_CLOUD_DEVICE_MODE=raspberry`. Для домашней проверки их не ставить. `ORNG_CLOUD_DEVICE_URL` поднимает облачного агента.

Проверки: `.\scripts\check.ps1`, либо по отдельности pytest из `backend/`, `npm run typecheck|test|build` из `frontend/`, `npm run test:unit` и `npm run test:workers` из `cloud/`. Сборки, которые пишут в один каталог, не запускать одновременно. Worker-тесты локальные. `wrangler deploy` и удалённые миграции — не проверка.

Spawn-worker (`audio/tempo_worker.py`) и helper вне checkout (`tests/test_helper_standalone_outside_repo.py`, `tests/test_updater_helper_subprocess.py`) должны оставаться рабочими. Эмуляция ARM не считается проверкой Pi.

## Git и площадка

Локальные коммиты — да. Push и переписывание истории — нет, пока это не попросили отдельно. Не делать `reset --hard`, `git clean`, force-push и слепой `git add` всего дерева.

Не коммитить секреты, `cloud/.dev.vars`, токен устройства, `config/runtime.yaml`, `config/instance.json`, `config/desk-role.json`, пакеты `dist-*`, `cloud/admin-dist`, записи площадки.

Установленная Raspberry и облако не обновляются из этого дерева сами. Имя каталога и старый отчёт не доказывают, какая версия сейчас на свете.

## Cloudflare-авторизация

Облако ORNG живёт только в аккаунте `c8415eaa4895941ba681d8ba1fe2e88e`. Авторизация — Account API Token проекта, не OAuth-профиль Wrangler.

- Токен лежит вне репозитория: `%LOCALAPPDATA%\ORNG-LED-CONTROL\cloudflare\api-token.dpapi` (DPAPI, только этот пользователь Windows). Для CI/автономного запуска — переменная `ORNG_CLOUDFLARE_API_TOKEN`. Глобальные `CLOUDFLARE_*` не ставить; профиль `second-project` и `--profile` не использовать.
- Облачные команды Wrangler только через `scripts/cloudflare/cf-wrangler.ps1` (из `cloud/`: `npm run cf:wrangler -- <args>`, `deploy`, `db:migrate:remote`). Обёртка перед каждой удалённой операцией проверяет токен и что он видит только этот аккаунт; при несовпадении блокирует. `--account-id`/`--profile` запрещены. Токен попадает в окружение только дочернего процесса.
- Диагностика: `npm run cf:auth` (`scripts/cloudflare/cf-doctor.ps1`). Задача планировщика «ORNG-LED-CONTROL Cloudflare auth doctor» (вход в систему + каждые 12 ч) сообщает владельцу только при `no_token`, `invalid`, `wrong_account` или близком истечении.
- Замена токена — только владелец: `scripts/cloudflare/cf-set-token.ps1` (скрытый ввод). Токен не просить в чате, не печатать, не писать в логи и файлы.
- Права токена (минимум): Account → Workers Scripts Edit, D1 Edit, Workers R2 Storage Edit, Account Settings Read. KV, Workers AI, Queues и cron-триггеры в коде не используются.
- Это не разрешение на deploy: правила «Безопасные проверки» выше остаются в силе.
