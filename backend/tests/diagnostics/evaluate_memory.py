"""Small paired memory evaluation with fictional data and an isolated SQLite database.

Run: python -m tests.diagnostics.evaluate_memory --output /tmp/aifriends-memory-eval.json
Uses real Gemini calls. Answers require human review against the supplied answer key.
"""
import argparse
import json
import os
import random
import tempfile
from pathlib import Path

os.environ['USE_GCS'] = 'False'
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')

import django
django.setup()

from django.conf import settings
from django.core.management import call_command
from django.db import connections
from django.contrib.auth.models import User
from web.models.character import Character, CharacterDetail
from web.models.friend import Friend, Message
from web.services.agent_service import AgentService, _create_base_llm
from web.utils.gemini_key import classify_gemini_error
from web.views.friend.message.memory.update import update_memory
from tests.diagnostics.diag_utils import load_test_key

CASES = [
    ('I am allergic to pistachios.', 'Which food am I allergic to?', 'pistachios'),
    ('My favorite drink is jasmine tea.', 'What is my favorite drink?', 'jasmine tea'),
    ('My cat is named Tofu.', 'What is my cat called?', 'Tofu'),
    ('I work as a bicycle mechanic.', 'What is my job?', 'bicycle mechanic'),
    ('My favorite color is teal.', 'What is my favorite color?', 'teal'),
    ('I play the cello on weekends.', 'What instrument do I play?', 'cello'),
    ('I am learning Italian.', 'What language am I learning?', 'Italian'),
    ('My birthday is on November 17.', 'When is my birthday?', 'November 17'),
    ('My favorite fruit is a mango.', 'What is my favorite fruit?', 'mango'),
    ('I prefer hiking over swimming.', 'Which activity do I prefer, hiking or swimming?', 'hiking'),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, help='JSON result file (must not already exist)')
    args = parser.parse_args()
    output = Path(args.output).expanduser().resolve()
    if output.exists():
        parser.error('output file already exists; choose a new path')
    key = load_test_key()
    with tempfile.TemporaryDirectory(prefix='aifriends-memory-eval-') as tmp:
        # Override before the first database connection. Nothing is written to the app database.
        connections['default'].settings_dict['NAME'] = str(Path(tmp) / 'eval.sqlite3')
        settings.MEDIA_ROOT = str(Path(tmp) / 'media')
        call_command('migrate', verbosity=0, interactive=False, skip_checks=True)
        user = User.objects.create_user(username='memory_eval', password='not-a-real-user')
        character = Character.objects.create(author=user.userprofile, name='Alex')
        CharacterDetail.objects.create(character=character, prompt='You are Alex, a friendly conversational companion. If you do not know a personal fact, say so rather than guessing.')
        friend = Friend.objects.create(me=user.userprofile, character=character)
        for statement, _, _ in CASES:
            Message.objects.create(friend=friend, user_message=statement, output='Thanks for telling me.')

        # This invokes the production extraction routine; the real app normally triggers it at 10 messages.
        update_memory(friend, api_key=key)
        friend.refresh_from_db()
        memory = friend.memory
        if not memory.strip():
            raise RuntimeError('Memory extraction produced no saved memory; no accuracy result can be calculated.')

        # The production agent sees five recent messages: make these unrelated to all target facts.
        for message in ['Hello again.', 'How is your day?', 'I enjoy talking with you.', 'That sounds nice.', 'Let us chat again.']:
            Message.objects.create(friend=friend, user_message=message, output='It is nice to talk with you.')

        results = {'design': '10 fictional facts; paired conditions; 5 unrelated recent turns; human scoring required',
                   'model': 'gemini-3.6-flash', 'memory': memory, 'cases': []}
        rng = random.Random(20261028)
        for index, (statement, question, expected) in enumerate(CASES, 1):
            row = {'id': index, 'fact': statement, 'question': question, 'expected': expected, 'answers': {}}
            conditions = ['memory_on', 'memory_off']
            rng.shuffle(conditions)
            for condition in conditions:
                friend.memory = memory if condition == 'memory_on' else ''
                agent = AgentService(friend, question, api_key=key)
                try:
                    response = _create_base_llm(key).invoke(agent.get_initial_messages())
                    row['answers'][condition] = {'response': response.text, 'score': None}
                except Exception as exc:
                    classified = classify_gemini_error(exc)
                    row['answers'][condition] = {'error': type(exc).__name__,
                                                  'error_code': classified.code if classified else 'unclassified',
                                                  'score': None}
                    results['cases'].append(row)
                    output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
                    print(f'Stopped after a model error; partial results saved to {output}')
                    raise SystemExit(1)
            results['cases'].append(row)
            print(f'Completed pair {index}/{len(CASES)}', flush=True)
        output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'Results saved to {output}. Manually score each response; do not count failures as incorrect.')


if __name__ == '__main__':
    main()
