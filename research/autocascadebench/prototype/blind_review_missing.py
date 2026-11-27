"""Request only a missing blinded pair; retain the original incomplete response."""
import json, os
from pathlib import Path
from dotenv import dotenv_values
from budget_guard import call
from openai import OpenAI
import truststore

work=Path('/Users/abikineev/Desktop/work')
out=work/'outputs/AutoCascadeBench_blind_review_20261127'
messages=json.loads((out/'messages.json').read_text())
pairs=json.loads((out/'input_snapshot.json').read_text())
responses=json.loads((out/'raw_response.json').read_text())['reviews']
missing={x['pair_id'] for x in pairs}-{x['pair_id'] for x in responses}
if missing != {'P037'}: raise ValueError('Unexpected missing IDs')
prefix=messages[1]['content'].split('\n\nДАННЫЕ:\n',1)[0]
prefix=prefix.replace('Для каждой пары', 'Для представленной пары').replace('все 40 ID один раз', 'ровно один ID')
messages[1]['content']=prefix+'\n\nДАННЫЕ:\n'+json.dumps([x for x in pairs if x['pair_id'] in missing],ensure_ascii=False,separators=(',',':'))
(out/'missing_request.json').write_text(json.dumps(messages,ensure_ascii=False,indent=2)+'\n')
key=os.environ.get('OPENAI_API_KEY') or dotenv_values(work/'tmp/cascade_openai/.env').get('OPENAI_API_KEY')
if not key: raise SystemExit('Missing API key')
truststore.inject_into_ssl()
client=OpenAI(api_key=key,timeout=120,max_retries=0)
response=call(out,'critic',client.chat.completions.create,'gpt-4o-mini',messages=messages,response_format={'type':'json_object'},temperature=0,seed=20261127,max_tokens=500)
(out/'missing_raw_response.json').write_text(response.choices[0].message.content or '',encoding='utf-8')
(out/'missing_response_metadata.json').write_text(json.dumps({'model':response.model,'finish_reason':response.choices[0].finish_reason,'prompt_tokens':response.usage.prompt_tokens,'completion_tokens':response.usage.completion_tokens},indent=2)+'\n')
print('Saved targeted response for the previously missing pair')
