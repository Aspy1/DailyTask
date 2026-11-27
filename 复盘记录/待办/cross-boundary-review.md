# Cross-boundary review proposals

Generated from import-records.json. Classifications apply the report rubric; R-CANDIDATE is not confirmed stable API.

```json
{
  "crossTopStatements": 287,
  "byClass": {
    "D-I18N": 43,
    "D-CORE": 3,
    "D-UI": 1,
    "D-PRIVATE": 1,
    "A-COMMAND": 2,
    "R-CANDIDATE": 237,
    "R-SUBPACKAGE": 0
  },
  "debtStatements": 48,
  "debtFingerprints": 47,
  "commandBridgeStatements": 2,
  "apiCandidateStatements": 237,
  "exactPackageStatements": 415
}
```

| Evidence | Caller domain | Target / source symbols | Class | Judgment |
|---|---|---|---|---|
| src/app.py:13 | src.app | src.i18n.loader:t | D-I18N | 入口旁路，建议迁移 |
| src/app.py:14 | src.app | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/app.py:15 | src.app | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/app.py:16 | src.app | src.services.git_sync:GitSync | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/app.py:17 | src.app | src.services.paths:get_data_dir | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/app.py:18 | src.app | src.services.plugin_manager:PluginManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/app.py:19 | src.app | src.services.reminder_preference:publish_reminder_preference | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/app.py:20 | src.app | src.services.reminder_service:ReminderService | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/app.py:21 | src.app | src.services.settings_manager:SettingsManager; src.services.settings_manager:migrate_legacy_scene_location | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/app.py:22 | src.app | src.services.single_instance:BAD_REQUEST_MESSAGE; src.services.single_instance:SINGLE_INSTANCE_KEY; src.services.single_instance:decode_request; src.services.single_instance:encode_reply; src.services.single_instance:feed_buffer | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/app.py:29 | src.app | src.ui.animations:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/app.py:30 | src.app | src.ui.main_window:MainWindow | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/app.py:31 | src.app | src.ui.styles.theme:FONT_CN; src.ui.styles.theme:SIZE_TITLE; src.ui.styles.theme:init_theme | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/app.py:50 | src.app | src.ui.styles.theme:configure_locale | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/app.py:223 | src.app | scripts.actions:run_argv_in_process | A-COMMAND | 合理的命令桥接精确例外 |
| src/services/ai_guard.py:251 | src.services | scripts.actions_core:(module) | D-CORE | 反向实现依赖，保留同源语义后迁移 |
| src/services/ai_instructions.py:129 | src.services | scripts.actions:run_in_process | A-COMMAND | 合理的命令桥接精确例外 |
| src/services/ai_prompts.py:20 | src.services | src.models.inventory:InventoryModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/ai_undo.py:38 | src.services | src.models.semester_paths:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/ai_undo.py:39 | src.services | src.models.base:file_lock | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/ai_undo.py:108 | src.services | src.models.semester:default_semester | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/ai_verify_inventory.py:8 | src.services | src.models.inventory:canonical_location; src.models.inventory:runs_out_date; src.models.inventory:worn_since_date | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/ai_verify_plans.py:40 | src.services | scripts.actions_core:match_course_from; scripts.actions_core:parse_date | D-CORE | 反向实现依赖，保留同源语义后迁移 |
| src/services/ai_verify_study.py:6 | src.services | src.models.study:StudyModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/ai_verify_study.py:7 | src.services | src.models.study:adopt | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/ai_verify.py:186 | src.services | src.models.semester_paths:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/ai_verify.py:247 | src.services | scripts.actions_core:parse_date | D-CORE | 反向实现依赖，保留同源语义后迁移 |
| src/services/ai_verify.py:333 | src.services | src.models.inventory:canonical_location | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/ai_verify.py:589 | src.services | src.models.inventory:canonical_location | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/ai_verify.py:605 | src.services | src.models.inventory:InventoryModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/budget.py:17 | src.services | src.models.inventory:days_until | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:22 | src.services | src.models.semester_paths:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:23 | src.services | src.models.base:DataCorrupted; src.models.base:Unreadable | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:24 | src.services | src.models.course:CourseModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:25 | src.services | src.models.daily_log:DailyLogModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:26 | src.services | src.models.exam:ExamModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:27 | src.services | src.models.expense:ExpenseModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:28 | src.services | src.models.habit:HabitModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:29 | src.services | src.models.inventory:InventoryModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:30 | src.services | src.models.membership_contacts:MembershipContactsModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:31 | src.services | src.models.routine:RoutineModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:32 | src.services | src.models.semester:DEFAULT_EXAM_WEEKS; src.models.semester:DEFAULT_PERIOD_COUNT; src.models.semester:DEFAULT_TOTAL_WEEKS | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:37 | src.services | src.models.semester_registry:SemesterRegistry | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:38 | src.services | src.models.study:StudyModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/data_manager.py:39 | src.services | src.models.task:TaskModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/hints.py:73 | src.services | src.models.inventory:needs_wash_now | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/hints.py:197 | src.services | src.models.semester_paths:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/hints.py:198 | src.services | src.models.course:CourseModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/hints.py:199 | src.services | src.models.semester_registry:SemesterRegistry | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/reminder_rules.py:13 | src.services | src.models.course:ATTENDANCE_LEAD_MINUTES; src.models.course:PERIOD_TIMES | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/reminder_rules.py:14 | src.services | src.models.inventory:InventoryModel; src.models.inventory:membership_days_left; src.models.inventory:renewal_due | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/reminder_service.py:26 | src.services | src.models.billing:apply_charge; src.models.billing:business_key; src.models.billing:charge_note; src.models.billing:due_today | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/services/reminder_service.py:32 | src.services | src.models.course:schedule_date | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/components/ai_panel.py:18 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/components/main_workspace.py:13 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/components/main_workspace.py:14 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/components/main_workspace.py:15 | src.ui | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/components/semester_text.py:7 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/components/semester_text.py:8 | src.ui | src.models.semester:STATE_ACTIVE; src.models.semester:STATE_EXAM; src.models.semester:STATE_EXPIRED; src.models.semester:STATE_INVALID; src.models.semester:STATE_NONE; src.models.semester:STATE_NOT_STARTED | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/components/sidebar.py:13 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/main_window.py:18 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/main_window.py:19 | src.ui | src.models.course:PERIOD_TIMES; src.models.course:schedule_date | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/main_window.py:20 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/main_window.py:21 | src.ui | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/main_window.py:22 | src.ui | src.services.weather_service:WeatherService | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/course_panel.py:17 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/course_panel.py:18 | src.ui | src.models.semester:DEFAULT_TOTAL_WEEKS; src.models.semester:STATE_ACTIVE; src.models.semester:STATE_EXPIRED; src.models.semester:STATE_NONE | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/course_panel.py:24 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/exam_panel.py:18 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/exam_panel.py:19 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/expense_cards.py:11 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/expense_inputs.py:8 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/expense_panel.py:22 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/expense_panel.py:23 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/expense_panel.py:24 | src.ui | src.services.finance:summary | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/habit_dialogs.py:20 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/habit_dialogs.py:21 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/habit_panel.py:16 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/habit_panel.py:17 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/inventory_cards.py:12 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/inventory_dialogs.py:26 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/inventory_dialogs.py:27 | src.ui | src.models.inventory:days_until | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/inventory_panel.py:16 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/inventory_panel.py:17 | src.ui | src.models.inventory:DEFAULT_LOCATION; src.models.inventory:HOME_LOCATION; src.models.inventory:MEMBERSHIP_CATEGORY; src.models.inventory:SIDE_HOME; src.models.inventory:SIDE_SCHOOL; src.models.inventory:InventoryModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/inventory_panel.py:25 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/inventory_text.py:13 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/inventory_text.py:14 | src.ui | src.models.billing:due_day_of; src.models.billing:installments_of; src.models.billing:is_active; src.models.billing:is_billing; src.models.billing:monthly_amount; src.models.billing:remaining | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/inventory_text.py:22 | src.ui | src.models.inventory:MEMBERSHIP_CATEGORY; src.models.inventory:InventoryModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/plugins_panel.py:19 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/provider_catalog.py:7 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/routine_dialog.py:9 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/routine_panel.py:25 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/routine_panel.py:26 | src.ui | src.models.routine:STATUS_DONE; src.models.routine:STATUS_SKIPPED | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/routine_panel.py:27 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/settings_panel.py:21 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/settings_panel.py:22 | src.ui | src.services.email_sender:EmailConfig | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/settings_panel.py:23 | src.ui | src.services.hermes_gateway:gateway_online; src.services.hermes_gateway:launch_gateway | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/settings_panel.py:24 | src.ui | src.services.paths:get_data_dir | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/settings_panel.py:25 | src.ui | src.services.reminder_preference:publish_reminder_preference | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/settings_panel.py:26 | src.ui | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/settings_panel.py:426 | src.ui | src.services.weather_store:read_json_safe | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/settings_panel.py:687 | src.ui | src.app:set_autostart | D-UI | UI 反向依赖组合根 |
| src/ui/panels/study_dialogs.py:11 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/study_dialogs.py:12 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/study_panel.py:20 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/study_panel.py:21 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/task_cells.py:25 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/task_cells.py:26 | src.ui | src.models.course:schedule_date | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/task_cells.py:27 | src.ui | src.services.attachments:human_size | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/task_detail_dialog.py:32 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/task_detail_dialog.py:33 | src.ui | src.services.attachments:MAX_FILE_BYTES; src.services.attachments:MAX_FILES_PER_TASK; src.services.attachments:AttachmentError; src.services.attachments:human_size | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/task_detail_dialog.py:39 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/task_panel.py:19 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/panels/task_panel.py:20 | src.ui | src.models.course:schedule_date | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/panels/task_panel.py:21 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/ai_approval_dialog.py:20 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/ai_approval_dialog.py:21 | src.ui | src.services.ai_approval:DEFAULT_TIMEOUT_S; src.services.ai_approval:TIMEOUT; src.services.ai_approval:ApprovalBroker; src.services.ai_approval:ApprovalRequest | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/api_test_dialog.py:13 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/api_test_dialog.py:14 | src.ui | src.services.api_service:ApiService | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/course_detail_dialog.py:17 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/course_detail_dialog.py:18 | src.ui | src.models.course:schedule_date | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/course_detail_dialog.py:19 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/course_table.py:29 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/course_table.py:30 | src.ui | src.models.course:ATTENDANCE_LEAD_MINUTES; src.models.course:PERIOD_TIMES | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/course_table.py:31 | src.ui | src.models.course_rules:slots_of | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/dialog_shell.py:29 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/email_test_worker.py:9 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/email_test_worker.py:10 | src.ui | src.services.email_sender:EmailConfig; src.services.email_sender:send_email_sync | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/hint_bar.py:15 | src.ui | src.models.course:schedule_date | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/hint_bar.py:16 | src.ui | src.services.hints:Hint; src.services.hints:load_weather; src.services.hints:today_hints | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/schedule_actions.py:23 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/schedule_filter.py:17 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/schedule_filter.py:18 | src.ui | src.models.daily_log:plan_category | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/schedule_focus.py:8 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/schedule_focus.py:9 | src.ui | src.models.course:PERIOD_TIMES; src.models.course:schedule_date | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/schedule_slots.py:9 | src.ui | src.models.course:PERIOD_TIMES | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/schedule_snapshot.py:12 | src.ui | src.i18n:tr | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/schedule_snapshot.py:13 | src.ui | src.models.course:PERIOD_TIMES | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/schedule_view.py:16 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/schedule_view.py:17 | src.ui | src.models.course:PERIOD_TIMES; src.models.course:schedule_date | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/schedule_view.py:18 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/semester_dialog.py:24 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/semester_dialog.py:25 | src.ui | src.models.semester:DEFAULT_EXAM_WEEKS; src.models.semester:DEFAULT_PERIOD_COUNT; src.models.semester:DEFAULT_TOTAL_WEEKS; src.models.semester:ISSUE_COURSE_WEEKS; src.models.semester:MAX_EXAM_WEEKS; src.models.semester:MAX_PERIOD_COUNT; src.models.semester:MAX_TOTAL_WEEKS; src.models.semester:MIN_PERIOD_COUNT; src.models.semester:MIN_TOTAL_WEEKS; src.models.semester:courses_out_of_week_range; src.models.semester:season_start_for | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/semester_dialog.py:38 | src.ui | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| src/ui/widgets/toggle_switch.py:7 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/weather_dialog.py:11 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/week_web_prototype.py:62 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| src/ui/widgets/week_web_prototype.py:128 | src.ui | src.i18n.loader:tr | D-I18N | 入口旁路，建议迁移 |
| scripts/acceptance_check.py:81 | scripts | src.models.semester_paths:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/acceptance_check.py:158 | scripts | src.app:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/acceptance_check.py:166 | scripts | src.app:App | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/acceptance_check.py:183 | scripts | src.ui.main_window:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/acceptance_check.py:184 | scripts | src.ui.panels.exam_panel:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/acceptance_check.py:185 | scripts | src.ui.panels.expense_panel:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/acceptance_check.py:186 | scripts | src.ui.panels.habit_panel:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/acceptance_check.py:187 | scripts | src.ui.panels.inventory_panel:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/acceptance_check.py:188 | scripts | src.ui.panels.task_panel:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/acceptance_check.py:189 | scripts | src.ui.widgets.course_table:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/acceptance_check.py:190 | scripts | src.ui.widgets.schedule_view:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/acceptance_check.py:553 | scripts | src.ui.widgets.semester_dialog:SemesterDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_backup.py:25 | scripts | src.models.semester_paths:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_backup.py:155 | scripts | src.models.base:file_lock | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_backups_cli.py:68 | scripts | src.models.base:file_lock | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_cmds_finance.py:18 | scripts | src.models.expense:FINANCE_FIELDS | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_cmds_finance.py:45 | scripts | src.services.finance:summary | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_cmds_items.py:16 | scripts | src.models.inventory:DEFAULT_LOCATION; src.models.inventory:MEMBERSHIP_CATEGORY; src.models.inventory:SIDE_SCHOOL; src.models.inventory:InventoryModel; src.models.inventory:apply_consume; src.models.inventory:canonical_location; src.models.inventory:next_item_id; src.models.inventory:runs_out_date; src.models.inventory:status_is_manual; src.models.inventory:worn_since_date | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_cmds_study.py:20 | scripts | src.models.study:MAX_MINUTES; src.models.study:StudyModel; src.models.study:adopt | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:37 | scripts | src.models.base:file_lock; src.models.base:fingerprint | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:38 | scripts | src.services.paths:get_data_dir | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:86 | scripts | src.models.semester_paths:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:163 | scripts | src.models.course:DEFAULT_COURSES | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:164 | scripts | src.models.daily_log:DEFAULT_DAILY_LOGS | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:165 | scripts | src.models.exam:DEFAULT_EXAMS | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:166 | scripts | src.models.expense:DEFAULT_EXPENSES | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:167 | scripts | src.models.habit:DEFAULT_HABITS | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:168 | scripts | src.models.inventory:DEFAULT_INVENTORY | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:169 | scripts | src.models.membership_contacts:DEFAULT_CONTACTS | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:170 | scripts | src.models.routine:DEFAULT_ROUTINES | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:171 | scripts | src.models.study:DEFAULT_STUDY | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:172 | scripts | src.models.task:DEFAULT_TASKS | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:291 | scripts | src.models.base:next_id | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_core.py:688 | scripts | src.models.expense:DEFAULT_EXPENSES | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions_receipt.py:18 | scripts | src.models.base:fingerprint | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions.py:421 | scripts | src.models.expense:DEFAULT_EXPENSES | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions.py:446 | scripts | src.models.daily_log:DEFAULT_DAILY_LOGS | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/actions.py:732 | scripts | src.services.single_instance:CHANNEL_DELEGATE; src.services.single_instance:CHANNEL_REFUSE; src.services.single_instance:delegate | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_alpha_probe.py:31 | scripts | src.services.ai_service:AIService; src.services.ai_service:AIWorker | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_alpha_probe.py:32 | scripts | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_alpha_probe.py:33 | scripts | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_eval.py:29 | scripts | src.services.ai_service:AIService; src.services.ai_service:AIWorker | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_eval.py:30 | scripts | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_eval.py:31 | scripts | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_eval.py:133 | scripts | src.models.inventory:InventoryModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_eval.py:162 | scripts | src.services.ai_service:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_eval.py:217 | scripts | src.services.ai_loop_guards:_claims_done | D-PRIVATE | 评估脚本跨域导入私有符号 |
| scripts/ai_items_probe.py:25 | scripts | src.models.inventory:InventoryModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_items_probe.py:26 | scripts | src.services.ai_service:AIService; src.services.ai_service:AIWorker | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_items_probe.py:27 | scripts | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_items_probe.py:28 | scripts | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_oversight_eval.py:24 | scripts | src.services.ai_approval:(module); src.services.ai_audit:(module); src.services.ai_guard:(module); src.services.ai_undo:(module); src.services.ai_verify:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_oversight_eval.py:25 | scripts | src.services.ai_instructions:InstructionParser | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_oversight_eval.py:26 | scripts | src.services.ai_prompts:data_envelope | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ai_oversight_eval.py:27 | scripts | src.services.ai_verify_coverage:check_ex; src.services.ai_verify_coverage:coverage_of | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/build_index.py:13 | scripts | src.models.semester_paths:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/hermes_actions.py:20 | scripts | src.models.semester_paths:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/hermes_actions.py:21 | scripts | src.models.inventory:ITEM_FIELDS; src.models.inventory:RENEW_WARNING_DAYS; src.models.inventory:SIDE_SCHOOL; src.models.inventory:InventoryModel; src.models.inventory:days_until; src.models.inventory:membership_days_left; src.models.inventory:renewal_due | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/hermes_actions.py:30 | scripts | src.services.ai_audit:(module); src.services.ai_guard:(module); src.services.ai_undo:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/hermes_actions.py:31 | scripts | src.services.paths:DATA_DIR_ENV; src.services.paths:get_data_dir | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/hermes_actions.py:220 | scripts | src.services.single_instance:BAD_REPLY_MESSAGE; src.services.single_instance:REFUSE_MESSAGE | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/hermes_reminders.py:13 | scripts | src.models.semester_paths:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/hermes_reminders.py:14 | scripts | src.models.course:schedule_date | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/hermes_reminders.py:15 | scripts | src.services.hermes_ledger:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/hermes_reminders.py:16 | scripts | src.services.hermes_ledger:delivery_diagnostics; src.services.hermes_ledger:ledger_states | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/hermes_reminders.py:20 | scripts | src.services.paths:get_data_dir | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/hermes_reminders.py:21 | scripts | src.services.reminder_preference:reminders_enabled | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/hermes_reminders.py:22 | scripts | src.services.reminder_rules:DDL_EMAIL_HOURS; src.services.reminder_rules:DDL_REMIND_DAYS; src.services.reminder_rules:collect_exam_items; src.services.reminder_rules:ddl_email_body; src.services.reminder_rules:ddl_email_due; src.services.reminder_rules:ddl_reminder_body; src.services.reminder_rules:ddl_reminder_due; src.services.reminder_rules:exam_reminder_due; src.services.reminder_rules:meal_slot_due | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_baseline.py:33 | scripts | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_baseline.py:85 | scripts | src.models.course:schedule_date | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_memory.py:121 | scripts | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_memory.py:122 | scripts | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_memory.py:123 | scripts | src.ui.components.main_workspace:MainWorkspace | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_memory.py:156 | scripts | src.ui.components.panel_factory:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_bench.py:26 | scripts | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_bench.py:27 | scripts | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_bench.py:62 | scripts | src.ui.components.panel_factory:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_bench.py:63 | scripts | src.ui.components.main_workspace:MainWorkspace | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_costs.py:20 | scripts | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_costs.py:21 | scripts | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_costs.py:53 | scripts | src.ui.panels.exam_panel:ExamPanel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_costs.py:54 | scripts | src.ui.panels.expense_panel:ExpensePanel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_costs.py:55 | scripts | src.ui.panels.habit_panel:HabitPanel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_costs.py:56 | scripts | src.ui.panels.inventory_panel:InventoryPanel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_costs.py:57 | scripts | src.ui.panels.routine_panel:RoutinePanel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_costs.py:58 | scripts | src.ui.panels.settings_panel:SettingsPanel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_costs.py:59 | scripts | src.ui.panels.study_panel:StudyPanel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_costs.py:60 | scripts | src.ui.panels.task_panel:TaskPanel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_panel_costs.py:61 | scripts | src.ui.widgets.schedule_view:ScheduleView | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_profile.py:26 | scripts | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_sqlite_bench.py:28 | scripts | src.services.task_store_sqlite:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/perf_week_web.py:25 | scripts | src.ui.widgets.week_web_prototype:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/send_digest.py:22 | scripts | src.models.semester_paths:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/send_digest.py:23 | scripts | src.models.course_rules:is_active_week | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/send_digest.py:24 | scripts | src.models.inventory:InventoryModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/send_digest.py:25 | scripts | src.models.semester:week_number_for | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/study_month_simulation.py:22 | scripts | src.models.study:StudyModel | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:41 | scripts | src.services.api_service:ApiService | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:42 | scripts | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:43 | scripts | src.services.plugin_manager:PluginManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:44 | scripts | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:45 | scripts | src.ui.animations:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:46 | scripts | src.ui.main_window:MainWindow | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:89 | scripts | src.ui.panels.settings_panel:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:92 | scripts | src.ui.main_window:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:93 | scripts | src.ui.panels.exam_panel:(module); src.ui.panels.expense_panel:(module); src.ui.panels.habit_panel:(module); src.ui.panels.inventory_panel:(module); src.ui.panels.task_panel:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:100 | scripts | src.ui.widgets.course_table:(module); src.ui.widgets.menu:(module); src.ui.widgets.schedule_actions:(module); src.ui.widgets.schedule_view:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:123 | scripts | src.services.weather_service:WeatherService | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:124 | scripts | src.ui.panels.exam_panel:ExamDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:125 | scripts | src.ui.panels.habit_panel:HabitDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:126 | scripts | src.ui.panels.study_dialogs:MistakeDialog; src.ui.panels.study_dialogs:MockDialog; src.ui.panels.study_dialogs:StudySessionDialog; src.ui.panels.study_dialogs:StudyTargetDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:132 | scripts | src.ui.widgets.api_test_dialog:ApiTestDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:133 | scripts | src.ui.widgets.course_detail_dialog:CourseDetailDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:134 | scripts | src.ui.widgets.semester_dialog:SemesterDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:135 | scripts | src.ui.widgets.weather_dialog:WeatherDetailDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_button_smoke.py:189 | scripts | src.ui.styles.theme:init_theme | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_render.py:44 | scripts | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_render.py:45 | scripts | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_render.py:46 | scripts | src.ui.animations:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_render.py:47 | scripts | src.ui.main_window:MainWindow | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_render.py:48 | scripts | src.ui.styles.theme:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_render.py:225 | scripts | src.ui.panels.inventory_dialogs:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_render.py:226 | scripts | src.ui.panels.exam_panel:ExamDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_render.py:227 | scripts | src.ui.panels.habit_panel:HabitDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_render.py:228 | scripts | src.ui.widgets.course_detail_dialog:CourseDetailDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_render.py:229 | scripts | src.ui.widgets.semester_dialog:SemesterDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_render.py:230 | scripts | src.ui.widgets.weather_dialog:WeatherDetailDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_visual_audit.py:33 | scripts | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_visual_audit.py:34 | scripts | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_visual_audit.py:35 | scripts | src.ui.animations:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_visual_audit.py:36 | scripts | src.ui.main_window:MainWindow | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_visual_audit.py:37 | scripts | src.ui.styles.theme:(module) | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_visual_audit.py:38 | scripts | src.ui.widgets.weather_dialog:WeatherDetailDialog | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_walkthrough.py:35 | scripts | src.services.ai_service:AIService | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_walkthrough.py:36 | scripts | src.services.data_manager:DataManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_walkthrough.py:37 | scripts | src.services.plugin_manager:PluginManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_walkthrough.py:38 | scripts | src.services.settings_manager:SettingsManager | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_walkthrough.py:39 | scripts | src.ui.main_window:MainWindow | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |
| scripts/ui_walkthrough.py:40 | scripts | src.ui.styles.theme:get_mode; src.ui.styles.theme:init_theme | R-CANDIDATE | 合理候选，符号稳定性需维护者确认 |

## Additional exact-package crossings inside one domain

These are not additional crossTop statements. Review shared UI component/style/widget interfaces separately.

| Evidence | Target / source symbols | Class |
|---|---|---|
| src/ui/animations.py:25 | src.ui.styles.theme:MOTION | R-SUBPACKAGE |
| src/ui/components/ai_panel.py:19 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:btn_ghost_qss; src.ui.styles.theme:font; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/components/ai_panel.py:28 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:16 | src.ui.animations:fade_in | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:20 | src.ui.panels.course_panel:CoursePanel | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:21 | src.ui.panels.exam_panel:ExamPanel | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:22 | src.ui.panels.expense_panel:ExpensePanel | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:23 | src.ui.panels.habit_panel:HabitPanel | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:24 | src.ui.panels.inventory_panel:InventoryPanel | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:25 | src.ui.panels.routine_panel:RoutinePanel | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:26 | src.ui.panels.settings_panel:SettingsPanel | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:27 | src.ui.panels.study_panel:StudyPanel | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:28 | src.ui.panels.task_panel:TaskPanel | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:29 | src.ui.styles.theme:MOTION; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:SIZE_SUBTITLE; src.ui.styles.theme:get_colors; src.ui.styles.theme:surface_color | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:37 | src.ui.widgets.course_detail_dialog:CourseDetailDialog | R-SUBPACKAGE |
| src/ui/components/main_workspace.py:38 | src.ui.widgets.schedule_view:ScheduleView | R-SUBPACKAGE |
| src/ui/components/sidebar.py:14 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY_M; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:font; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/main_window.py:24 | src.ui.components.click_label:ClickLabel | R-SUBPACKAGE |
| src/ui/main_window.py:25 | src.ui.components.main_workspace:MainWorkspace | R-SUBPACKAGE |
| src/ui/main_window.py:26 | src.ui.components.semester_text:ALERT_STATES; src.ui.components.semester_text:semester_state_text | R-SUBPACKAGE |
| src/ui/main_window.py:27 | src.ui.components.sidebar:Sidebar | R-SUBPACKAGE |
| src/ui/main_window.py:28 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:SIZE_SUBTITLE; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/main_window.py:35 | src.ui.widgets.menu:add_action; src.ui.widgets.menu:new_menu; src.ui.widgets.menu:show_at_cursor; src.ui.widgets.menu:show_below | R-SUBPACKAGE |
| src/ui/main_window.py:36 | src.ui.widgets.semester_dialog:SemesterDialog | R-SUBPACKAGE |
| src/ui/main_window.py:37 | src.ui.widgets.weather_dialog:WeatherDetailDialog | R-SUBPACKAGE |
| src/ui/main_window.py:214 | src.ui.styles.theme:switch_theme | R-SUBPACKAGE |
| src/ui/panels/course_panel.py:25 | src.ui.components.semester_text:semester_state_text | R-SUBPACKAGE |
| src/ui/panels/course_panel.py:26 | src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:font; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/panels/course_panel.py:27 | src.ui.widgets.course_table:CourseTable | R-SUBPACKAGE |
| src/ui/panels/course_panel.py:28 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/course_panel.py:29 | src.ui.widgets.semester_dialog:SemesterDialog | R-SUBPACKAGE |
| src/ui/panels/course_panel.py:247 | src.ui.widgets.course_table:toggle_course_attendance | R-SUBPACKAGE |
| src/ui/panels/exam_panel.py:20 | src.ui.styles.cards:Card | R-SUBPACKAGE |
| src/ui/panels/exam_panel.py:21 | src.ui.styles.theme:CIRCLE_BADGE; src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY_M; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:font; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/panels/exam_panel.py:30 | src.ui.widgets.dialog_shell:action_row; src.ui.widgets.dialog_shell:cap_height; src.ui.widgets.dialog_shell:form_row; src.ui.widgets.dialog_shell:make_scrollable | R-SUBPACKAGE |
| src/ui/panels/exam_panel.py:31 | src.ui.widgets.menu:add_action; src.ui.widgets.menu:new_menu; src.ui.widgets.menu:show_at | R-SUBPACKAGE |
| src/ui/panels/exam_panel.py:36 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/exam_panel.py:37 | src.ui.widgets.rounded_input:RoundedLineEdit | R-SUBPACKAGE |
| src/ui/panels/exam_panel.py:84 | src.ui.widgets.empty_state:empty_state | R-SUBPACKAGE |
| src/ui/panels/expense_cards.py:12 | src.ui.styles.theme:RADIUS; src.ui.styles.theme:SIZE_BODY; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_SUBTITLE; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/panels/expense_inputs.py:9 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:RADIUS; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:get_colors; src.ui.styles.theme:mark_accent_button; src.ui.styles.theme:size_small_button | R-SUBPACKAGE |
| src/ui/panels/expense_inputs.py:17 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/expense_inputs.py:18 | src.ui.widgets.rounded_input:RoundedComboBox; src.ui.widgets.rounded_input:RoundedLineEdit | R-SUBPACKAGE |
| src/ui/panels/expense_panel.py:26 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:RADIUS; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:combo_qss; src.ui.styles.theme:font; src.ui.styles.theme:get_colors; src.ui.styles.theme:input_qss; src.ui.styles.theme:is_accent_button | R-SUBPACKAGE |
| src/ui/panels/expense_panel.py:36 | src.ui.widgets.flow_grid:FlowGrid | R-SUBPACKAGE |
| src/ui/panels/expense_panel.py:37 | src.ui.widgets.menu:add_action; src.ui.widgets.menu:add_separator; src.ui.widgets.menu:new_menu; src.ui.widgets.menu:show_below | R-SUBPACKAGE |
| src/ui/panels/expense_panel.py:43 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/habit_dialogs.py:22 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/panels/habit_dialogs.py:23 | src.ui.widgets.dialog_shell:action_row; src.ui.widgets.dialog_shell:cap_height; src.ui.widgets.dialog_shell:form_row; src.ui.widgets.dialog_shell:make_scrollable | R-SUBPACKAGE |
| src/ui/panels/habit_dialogs.py:24 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/habit_dialogs.py:25 | src.ui.widgets.rounded_input:RoundedComboBox; src.ui.widgets.rounded_input:RoundedLineEdit | R-SUBPACKAGE |
| src/ui/panels/habit_panel.py:19 | src.ui.styles.cards:Card | R-SUBPACKAGE |
| src/ui/panels/habit_panel.py:20 | src.ui.styles.theme:FAB; src.ui.styles.theme:SIZE_BODY; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:SIZE_FAB; src.ui.styles.theme:SIZE_TINY; src.ui.styles.theme:font; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/panels/habit_panel.py:30 | src.ui.widgets.flow_grid:FlowGrid | R-SUBPACKAGE |
| src/ui/panels/habit_panel.py:31 | src.ui.widgets.menu:add_action; src.ui.widgets.menu:new_menu; src.ui.widgets.menu:show_at_cursor | R-SUBPACKAGE |
| src/ui/panels/habit_panel.py:36 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/inventory_cards.py:13 | src.ui.styles.cards:card | R-SUBPACKAGE |
| src/ui/panels/inventory_cards.py:14 | src.ui.styles.theme:CONTROLS; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:SIZE_TINY; src.ui.styles.theme:SPACING | R-SUBPACKAGE |
| src/ui/panels/inventory_dialogs.py:28 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:RADIUS; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/panels/inventory_dialogs.py:29 | src.ui.widgets.dialog_shell:DialogShell; src.ui.widgets.dialog_shell:action_row; src.ui.widgets.dialog_shell:form_row | R-SUBPACKAGE |
| src/ui/panels/inventory_dialogs.py:30 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/inventory_dialogs.py:31 | src.ui.widgets.rounded_input:RoundedLineEdit | R-SUBPACKAGE |
| src/ui/panels/inventory_panel.py:35 | src.ui.styles.cards:card | R-SUBPACKAGE |
| src/ui/panels/inventory_panel.py:36 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:RADIUS; src.ui.styles.theme:SIZE_BODY; src.ui.styles.theme:SIZE_BODY_M; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:SIZE_ICON; src.ui.styles.theme:SIZE_TINY; src.ui.styles.theme:font; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/panels/inventory_panel.py:48 | src.ui.widgets.flow_grid:FlowGrid | R-SUBPACKAGE |
| src/ui/panels/inventory_panel.py:49 | src.ui.widgets.menu:add_action; src.ui.widgets.menu:add_separator; src.ui.widgets.menu:new_menu; src.ui.widgets.menu:show_at_cursor; src.ui.widgets.menu:show_below | R-SUBPACKAGE |
| src/ui/panels/inventory_panel.py:56 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/plugins_panel.py:20 | src.ui.styles.cards:card | R-SUBPACKAGE |
| src/ui/panels/plugins_panel.py:21 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/panels/plugins_panel.py:22 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/routine_dialog.py:10 | src.ui.styles.theme:FIELD_H | R-SUBPACKAGE |
| src/ui/panels/routine_dialog.py:11 | src.ui.widgets.dialog_shell:DialogShell; src.ui.widgets.dialog_shell:action_row; src.ui.widgets.dialog_shell:form_row | R-SUBPACKAGE |
| src/ui/panels/routine_dialog.py:12 | src.ui.widgets.rounded_input:RoundedLineEdit | R-SUBPACKAGE |
| src/ui/panels/routine_panel.py:29 | src.ui.styles.cards:Card | R-SUBPACKAGE |
| src/ui/panels/routine_panel.py:30 | src.ui.styles.theme:RADIUS; src.ui.styles.theme:SIZE_BODY; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:font; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/panels/routine_panel.py:38 | src.ui.widgets.menu:add_action; src.ui.widgets.menu:new_menu; src.ui.widgets.menu:show_at_cursor | R-SUBPACKAGE |
| src/ui/panels/routine_panel.py:39 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/routine_panel.py:321 | src.ui.widgets.empty_state:empty_state | R-SUBPACKAGE |
| src/ui/panels/settings_panel.py:27 | src.ui.styles.cards:card | R-SUBPACKAGE |
| src/ui/panels/settings_panel.py:28 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY; src.ui.styles.theme:SIZE_BODY_L; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:btn_primary_qss; src.ui.styles.theme:btn_secondary_qss; src.ui.styles.theme:combo_qss; src.ui.styles.theme:font; src.ui.styles.theme:get_colors; src.ui.styles.theme:input_qss; src.ui.styles.theme:size_small_button | R-SUBPACKAGE |
| src/ui/panels/settings_panel.py:41 | src.ui.widgets.dialog_shell:form_row | R-SUBPACKAGE |
| src/ui/panels/settings_panel.py:42 | src.ui.widgets.email_test_worker:EmailTestWorker | R-SUBPACKAGE |
| src/ui/panels/settings_panel.py:43 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/settings_panel.py:44 | src.ui.widgets.rounded_input:RoundedLineEdit | R-SUBPACKAGE |
| src/ui/panels/settings_panel.py:45 | src.ui.widgets.toggle_switch:ToggleSwitch | R-SUBPACKAGE |
| src/ui/panels/settings_panel.py:676 | src.ui.animations:(module) | R-SUBPACKAGE |
| src/ui/panels/study_dialogs.py:13 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:spin_qss | R-SUBPACKAGE |
| src/ui/panels/study_dialogs.py:14 | src.ui.widgets.dialog_shell:DialogShell; src.ui.widgets.dialog_shell:action_row; src.ui.widgets.dialog_shell:form_row | R-SUBPACKAGE |
| src/ui/panels/study_dialogs.py:15 | src.ui.widgets.rounded_input:RoundedComboBox; src.ui.widgets.rounded_input:RoundedLineEdit | R-SUBPACKAGE |
| src/ui/panels/study_panel.py:28 | src.ui.styles.cards:Card; src.ui.styles.cards:card | R-SUBPACKAGE |
| src/ui/panels/study_panel.py:29 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:RADIUS; src.ui.styles.theme:SIZE_BODY; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:SIZE_SUBTITLE; src.ui.styles.theme:btn_primary_qss; src.ui.styles.theme:btn_secondary_qss; src.ui.styles.theme:font; src.ui.styles.theme:get_colors; src.ui.styles.theme:mark_accent_button; src.ui.styles.theme:size_small_button | R-SUBPACKAGE |
| src/ui/panels/study_panel.py:43 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/task_cells.py:28 | src.ui.styles.theme:CONTROLS; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:SPACING; src.ui.styles.theme:btn_secondary_qss; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/panels/task_cells.py:36 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/task_detail_dialog.py:40 | src.ui.styles.theme:CONTROLS; src.ui.styles.theme:LAYOUT; src.ui.styles.theme:RADIUS; src.ui.styles.theme:SIZE_BODY_L; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:SPACING; src.ui.styles.theme:btn_ghost_qss; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/panels/task_detail_dialog.py:50 | src.ui.widgets.dialog_shell:DialogShell; src.ui.widgets.dialog_shell:action_row | R-SUBPACKAGE |
| src/ui/panels/task_detail_dialog.py:51 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/panels/task_panel.py:39 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:font; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/panels/task_panel.py:40 | src.ui.widgets.empty_state:empty_state | R-SUBPACKAGE |
| src/ui/panels/task_panel.py:41 | src.ui.widgets.menu:add_action; src.ui.widgets.menu:add_separator; src.ui.widgets.menu:new_menu; src.ui.widgets.menu:show_below | R-SUBPACKAGE |
| src/ui/panels/task_panel.py:47 | src.ui.widgets.rounded_button:RoundedButton | R-SUBPACKAGE |
| src/ui/widgets/ai_approval_dialog.py:27 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/widgets/api_test_dialog.py:15 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:font; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/widgets/course_detail_dialog.py:20 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_TITLE; src.ui.styles.theme:font; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/widgets/course_table.py:32 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:RADIUS; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_TINY; src.ui.styles.theme:SPACING; src.ui.styles.theme:get_colors; src.ui.styles.theme:surface_color | R-SUBPACKAGE |
| src/ui/widgets/dialog_shell.py:30 | src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:btn_danger_qss; src.ui.styles.theme:btn_primary_qss; src.ui.styles.theme:btn_secondary_qss; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/widgets/empty_state.py:10 | src.ui.styles.cards:card | R-SUBPACKAGE |
| src/ui/widgets/empty_state.py:11 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_SUBTITLE; src.ui.styles.theme:SPACING; src.ui.styles.theme:font; src.ui.styles.theme:get_colors; src.ui.styles.theme:mark_accent_button; src.ui.styles.theme:size_small_button | R-SUBPACKAGE |
| src/ui/widgets/hint_bar.py:17 | src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/widgets/menu.py:27 | src.ui.animations:fade_popup | R-SUBPACKAGE |
| src/ui/widgets/menu.py:28 | src.ui.styles.theme:menu_qss | R-SUBPACKAGE |
| src/ui/widgets/rounded_button.py:20 | src.ui.styles.theme:RADIUS; src.ui.styles.theme:get_colors; src.ui.styles.theme:qcolor | R-SUBPACKAGE |
| src/ui/widgets/rounded_button.py:21 | src.ui.styles.theme:remap_colors | R-SUBPACKAGE |
| src/ui/widgets/rounded_input.py:19 | src.ui.styles.theme:RADIUS; src.ui.styles.theme:combo_qss; src.ui.styles.theme:get_colors; src.ui.styles.theme:input_qss; src.ui.styles.theme:qcolor | R-SUBPACKAGE |
| src/ui/widgets/schedule_actions.py:24 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/widgets/schedule_filter.py:19 | src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/widgets/schedule_focus.py:10 | src.ui.styles.cards:card | R-SUBPACKAGE |
| src/ui/widgets/schedule_focus.py:11 | src.ui.styles.theme:SPACING; src.ui.styles.theme:font | R-SUBPACKAGE |
| src/ui/widgets/schedule_view.py:19 | src.ui.components.click_label:ClickLabel | R-SUBPACKAGE |
| src/ui/widgets/schedule_view.py:20 | src.ui.panels.course_panel:CoursePanel | R-SUBPACKAGE |
| src/ui/widgets/schedule_view.py:21 | src.ui.styles.cards:card | R-SUBPACKAGE |
| src/ui/widgets/schedule_view.py:22 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY_L; src.ui.styles.theme:SIZE_BODY_M; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:font; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/widgets/semester_dialog.py:39 | src.ui.components.semester_text:issue_text; src.ui.components.semester_text:semester_state_text | R-SUBPACKAGE |
| src/ui/widgets/semester_dialog.py:40 | src.ui.styles.theme:FIELD_H; src.ui.styles.theme:SIZE_BODY_L; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/widgets/toggle_switch.py:8 | src.ui.styles.theme:TOGGLE_H; src.ui.styles.theme:TOGGLE_W; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| src/ui/widgets/weather_dialog.py:12 | src.ui.styles.cards:card | R-SUBPACKAGE |
| src/ui/widgets/weather_dialog.py:13 | src.ui.styles.theme:LAYOUT; src.ui.styles.theme:SIZE_BODY; src.ui.styles.theme:SIZE_BODY_M; src.ui.styles.theme:SIZE_BODY_S; src.ui.styles.theme:SIZE_CAPTION; src.ui.styles.theme:SIZE_SUBTITLE; src.ui.styles.theme:SIZE_TINY; src.ui.styles.theme:SIZE_TITLE; src.ui.styles.theme:get_colors | R-SUBPACKAGE |
| scripts/hermes_actions.py:19 | scripts.hermes_plugin.tools:validate_request | R-SUBPACKAGE |
