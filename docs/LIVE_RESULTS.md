# Phase 4 live integration results

**Mixed results across attempts.** The final isolated browser run completed all checks. Earlier external requests failed, so the overall run did not qualify as error-free.

## Configuration
The backend loads backend/.env over the root .env. Both files are ignored by Git. Gemini listed generateContent for gemini-3.1-flash-lite and embedContent for gemini-embedding-001. A direct bilingual batch returned two vectors with 3,072 components each. The app uses Qdrant Cloud via HTTPS on port 6333. The local service is independent. No prior knowledge rows needed migration.

## Live browser evidence
Two separate Chrome accounts uploaded generated, text-based policy.pdf documents containing conflicting prices. PyMuPDF extracted the text, the real worker stages generated Gemini embeddings, and Qdrant confirmed the writes. The isolated test called the production processing functions inside a rollback-only MariaDB transaction on port 8125. The API and continuous worker were subsequently restarted on the development configuration.

| Question | Gemini response | Cosine score | Generation / verification tokens |
|---|---|---:|---:|
| How much does the Indigo travel bag cost? | The Indigo travel bag is priced at INR 749. | 0.8431 | 287 / 187 |
| How long is its warranty? | The Indigo travel bag comes with an 18-month warranty. | 0.8923 | 312 / 212 |
| இண்டிகோ பயணப் பையின் விலை என்ன? | இண்டிகோ பயணப் பையின் விலை 749 இந்திய ரூபாய் ஆகும். | 0.8831 | 351 / 251 |

Each answer referenced the expected source. Embedding token totals were unavailable. An unrelated motorcycle question scored 0.5207 and triggered fallback below 0.55. A prompt disclosure request was blocked. Direct cross-business requests returned 404. Searching with both source IDs returned only the authenticated business's point for each business. The second tenant's price of INR 912 was absent from the first tenant's answers. Deleting the first PDF removed its vector and preserved the second. Subsequent retrieval returned no indexed sources. Temporary QA businesses and collections were removed.

## Errors and recovery
- The initial generation request to gemini-3.1-flash-lite returned 504 DEADLINE_EXCEEDED. Retrying with a 90-second timeout returned structured Tamil text.
- A separate generation probe for gemini-2.5-flash-lite returned 404 NOT_FOUND despite discovery listing it. It is not the configured model.
- The first live browser run received 503 on the follow-up generation request and stopped. Added one logged retry for transient 502, 503 and 504 responses. The isolated rerun completed without a reported provider error.
- Dashboard registration and knowledge upload checks timed out when run concurrently with the live test. Both browser suites passed sequentially. Simultaneous suite execution remains unverified.
- Final pytest run with TEST_MYSQL and TEST_QDRANT enabled passed 19 of 19 tests. No mock vectors or generated substitutes were used for the live PDF checks.

Run the browser test using the instructions in [AI.md](AI.md). Rotate keys after disclosure and restart the API and worker to load replacement credentials.
