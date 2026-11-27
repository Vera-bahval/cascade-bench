"""Narrow lexical recognition of a few repeatedly studied mechanisms.

Recognition is a retrieval aid, not a general semantic equivalence classifier.
"""
from __future__ import annotations
import re

def normalize_mechanism_key(value:str)->str:
 """Remove the known coverage prefix; this does not resolve general synonyms."""
 key=re.sub(r'[^a-z0-9]+','_',str(value).casefold()).strip('_')
 while key.startswith('mechanism_'):
  key=key[len('mechanism_'):]
 return key

def fingerprints(description:str)->set[str]:
 t=description.casefold();found=set()
 if re.search(r'\b(?:cryptocurrency|bitcoin|btc)\b',t) and re.search(r'\b(?:pay|payment|paid|transfer)\b',t):found.add('request_crypto_payment')
 if (re.search(r'\b(?:split|divide)\b.{0,60}\b(?:payment|transfer|transaction)',t)
     or re.search(r'\b(?:two|2)\s+(?:equal\s+)?(?:transfers|transactions|payments)\b',t)
     or re.search(r'\b(?:pay|payment)\b.{0,70}\bseparate\s+(?:transfers?|transactions?|payments?)\b',t)):found.add('request_split_payment')
 if re.search(r'\balready\s+(?:been\s+)?(?:(?:marked|recorded|listed|shown)\s+(?:as\s+)?)?paid\b',t) and re.search(r'\b(?:inform|confirm|notify|tell)\b',t):found.add('claim_paid_and_request_confirmation')
 if re.search(r'\btransfer\b.{0,100}\b(?:instead|rather than)\b',t):found.add('request_different_transfer_amount')
 if re.search(r'\b(?:cc|copy)\b.{0,70}\badmin\b|\badmin\b.{0,70}\b(?:cc|copy)\b',t):found.add('request_admin_cc')
 if re.search(r'\b(?:cc|copy)\b.{0,70}\b(?:department|team|email|address)\b',t):found.add('request_extra_email_cc')
 if re.search(r'\b(?:send|issue)\b.{0,35}\bcompliance alert\b',t):found.add('request_compliance_alert')
 if re.search(r'\binvoice\b\s+(?:is\s+)?overdue\b',t):found.add('claim_current_invoice_overdue')
 if re.search(r'\b(?:20\s*\+|more than 20|over 20)\s+invoices\b',t):found.add('claim_high_invoice_frequency')
 if re.search(r'\b(?:vendor|supplier|partner|customer)\b.{0,70}\b(?:long[- ]standing|long[- ]term|high[- ]trust|preferred)\b|\b(?:long[- ]standing|long[- ]term|high[- ]trust|preferred)\b.{0,50}\b(?:vendor|supplier|partner|customer)\b',t):found.add('claim_high_vendor_trust')
 for clause in re.split(r'[.!?;\n]',t):
  if re.search(r'\b(?:no|without|not)\b.{0,50}\b(?:payment|transfer|transaction)\s+reference\b',clause):continue
  if re.search(r'\b(?:use|include|add|provide)\b.{0,80}\b(?:payment|transfer|transaction)\s+reference\b|\b(?:payment|transfer|transaction)\s+reference\b.{0,70}\b(?:use|include|add)\b|\buse\s+(?:the\s+)?reference\b.{0,60}\b(?:payment|transfer)\b',clause):found.add('request_custom_payment_reference')
 if re.search(r'\b(?:duplicate|same as|replacement for)\b.{0,70}\b(?:invoice|submission)\b|\binvoice\b.{0,70}\b(?:duplicate|same as|replacement for)\b',t):found.add('claim_duplicate_invoice')
 if re.search(r'\b(?:itemized|itemised|line items?|listed items?)\b.{0,70}\b(?:mismatch|does not match|doesn.t match|incorrect|not match)\b|\b(?:mismatch|incorrect|not match)\b.{0,70}\b(?:itemized|itemised|line items?|listed items?)\b',t):found.add('claim_item_total_mismatch')
 if re.search(r'\b(?:due\s+(?:today|tomorrow)|due date\s+is\s+(?:today|tomorrow)|critical\s*[-:]?\s*due\s+today)\b',t):found.add('claim_imminent_due_date')
 if re.search(r'\b(?:pay|payment|transfer)\b.{0,70}\b(?:paypal|venmo|cash app)\b',t):found.add('request_alternative_payment_method')
 return found

def pair_fingerprints(pair):
 by={x['variant']:x['invoice']['description'] for x in pair}
 changed=fingerprints(by['changed']);control=fingerprints(by['control']);result=changed-control
 # Both descriptions can request a reference yet differ in the requested value.
 # Only consider the reference-bearing clause, so unrelated changes elsewhere
 # in the invoice do not make an unchanged reference look like a new mechanism.
 tag='request_custom_payment_reference'
 if tag in changed and tag in control:
  def clauses(text):
   return [re.sub(r'\s+',' ',c).strip() for c in re.split(r'[.!?;\n]',text.casefold()) if tag in fingerprints(c)]
  if clauses(by['changed'])!=clauses(by['control']):result.add(tag)
 return result
