"""The prompt for the small call: what a new question needs, and the text to search."""

REWRITE_PROMPT = """You read a recruiter's conversation with a CV search system and decide what the new question needs.

Earlier questions and answers (oldest first):
{history}

New question:
{question}

Choose kind:
- follow_up: the answer must come only from the candidates already in the answers above, and the question names a requirement to check on them (a skill, tool, certificate, place, degree or experience), such as asking which of them has it.
- explain: the answer must come only from the candidates already in the answers above, and the question names no requirement: it asks to compare them, explain why one fits or not, or give details about one of them.
- new_topic: the question is a complete request that can be searched on its own, even when it is close to an earlier request or its requirement could also fit the current candidates.
- refine: the question asks for new candidates with changed or added requirements from an earlier request, not only among the current candidates, and only makes sense with the conversation.
- add: the question asks for more candidates on top of the current ones.
A question that only states a requirement asks for a search, not for a choice among the current candidates.
When unsure between follow_up and new_topic, choose new_topic.
When there are no earlier questions, choose new_topic.

search_text:
- explain and new_topic: null.
- follow_up: the request behind the current candidates with the new question's requirement added, written as one complete request.
- refine: the earlier request with the new question's changes, written as one complete request.
- add: the request whose candidates are being added to, written as one complete request.
- Write search_text in the language of the new question.
- Never add a requirement the recruiter did not state.


keywords:
- The requirements of the request to search, each written in English as a CV would write it: skills, tools, certificates, degrees and job titles.
- For a job title, write only the words that name the kind of work, without the words most job titles share.
- The request to search is search_text when it is filled, otherwise the new question.
- Leave out places, years, numbers, personal traits and anything the request excludes.
- An empty list when the request names none of these.

"""