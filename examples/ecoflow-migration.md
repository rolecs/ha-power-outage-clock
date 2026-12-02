# Міграція з sensor.voe_api (ланцюжок power_outages / сервер :3000)
#
# Пакет ha-outage-clock дає той самий контракт даних, але під новим
# іменем сенсора: sensor.power_outage_schedule.
#
# Що вже враховано в пакеті:
# - бінарний сенсор «Електропостачання» є прикладом у файлі
#   examples/electricity-binary-sensor.yaml — він читає новий сенсор,
#   нічого міняти не треба, тільки додати його в configuration.yaml.
#
# Що треба поміняти вручну (один раз):
# - У своїх автоматизаціях EcoFlow (наприклад, «River 2 Pro Smart Charging»)
#   замінити в шаблонах Jinja:
#       state_attr('sensor.voe_api', 'data')
#     на:
#       state_attr('sensor.power_outage_schedule', 'data')
#     У Smart Charging таких місць два (умова і розрахунок потужності).
# - input_number.ecoflow_down_streak лишається у вашій конфігурації —
#   він не входить у цей пакет.
# - Старий REST-сенсор sensor.voe_rest, rest_command voe_refresh і
#   автоматизація форсу оновлення сервера більше не потрібні: видаліть
#   їх з configuration.yaml / automations.yaml, а сервер :3000 і pm2
#   зупиніть тільки після того, як новий сенсор покаже правильні дані.
# - Старий сенсор sensor.voe_api видаліть з реєстру сутностей
#   (Налаштування → Пристрої та служби → Сутності), щоб не лишився
#   «unavailable, restored».
