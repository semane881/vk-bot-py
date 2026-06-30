import os
import logging
import datetime
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from vk_api import VkApi
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
from vk_api.utils import get_random_id
from apscheduler.schedulers.background import BackgroundScheduler

logging.basicConfig(level=logging.INFO)

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:5432@localhost/vk_bot_db")
Base = declarative_base()

class Task(Base):
    __tablename__ = 'tasks'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, index=True)
    text = Column(String, nullable=False)
    remind_at = Column(DateTime)
    is_done = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

engine = create_engine(DATABASE_URL)
Session = sessionmaker(bind=engine)
session = Session()

TOKEN = os.getenv("VK_TOKEN")
if not TOKEN:
    raise ValueError("VK_TOKEN не задан")
vk_session = VkApi(token=TOKEN)
vk = vk_session.get_api()

def send_message(peer_id, text):
    try:
        vk.messages.send(peer_id=peer_id, message=text, random_id=get_random_id())
    except Exception as e:
        logging.error(f"Ошибка отправки: {e}")

def handle_add_task(user_id, text):
    parts = text.split(' ')
    if len(parts) < 4:
        send_message(user_id, "Используйте: /add [текст] ГГГГ-ММ-ДД ЧЧ:ММ")
        return
    time_str = f"{parts[-2]} {parts[-1]}"
    task_text = " ".join(parts[1:-2])
    try:
        remind_time = datetime.datetime.strptime(time_str, "%Y-%m-%d %H:%M")
        new_task = Task(user_id=user_id, text=task_text, remind_at=remind_time)
        session.add(new_task)
        session.commit()
        send_message(user_id, f"Задача добавлена! Напомню: {remind_time.strftime('%d.%m.%Y в %H:%M')}")
    except ValueError:
        send_message(user_id, "Ошибка формата даты!")

def handle_list_tasks(user_id):
    tasks = session.query(Task).filter(Task.user_id == user_id, Task.is_done == False).order_by(Task.remind_at).all()
    if not tasks:
        send_message(user_id, "Нет активных задач.")
        return
    reply = "Ваши задачи:\n"
    for i, t in enumerate(tasks, 1):
        reply += f"{i}. {t.text} — {t.remind_at.strftime('%d.%m %H:%M')}\n"
    send_message(user_id, reply)

def check_reminders():
    local_session = Session()
    now = datetime.datetime.now()
    tasks = local_session.query(Task).filter(Task.remind_at <= now, Task.is_done == False).all()
    for t in tasks:
        send_message(t.user_id, f"Напоминание: {t.text}")
        t.is_done = True
        local_session.commit()
    local_session.close()

if __name__ == "__main__":
    Base.metadata.create_all(engine)
    group_info = vk.groups.getById()
    group_id = group_info[0]['id']

    scheduler = BackgroundScheduler()
    scheduler.add_job(check_reminders, 'interval', minutes=1)
    scheduler.start()

    logging.info("Бот запущен...")
    longpoll = VkBotLongPoll(vk_session, group_id)

    for event in longpoll.listen():
        if event.type == VkBotEventType.MESSAGE_NEW:
            text = event.obj.message['text']
            user_id = event.obj.message['peer_id']
            logging.info(f"Получено от {user_id}: {text}")
            if text.startswith("/add"):
                handle_add_task(user_id, text)
            elif text == "/list":
                handle_list_tasks(user_id)
            else:
                send_message(user_id, "Доступные команды:\n/add [текст] ГГГГ-ММ-ДД ЧЧ:ММ\n/list")