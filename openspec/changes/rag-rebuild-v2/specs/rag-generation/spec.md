## ADDED Requirements

### Requirement: Cloud generation through the allowlisted model

Answer generation SHALL use DeepSeek V4.1 Flash 1017 (`opencode-go/deepseek-v4.1-flash`) through the LiteLLM proxy at `http://127.0.0.1:49015`. No local generation model and no Ollama path SHALL remain in the rebuilt flow. The proxy key SHALL be read from configuration at call time and never printed, logged, committed or sent in a prompt.

#### Scenario: no local generation fallback

- **When** the generation provider is unreachable
- **Then** the request fails loudly with a bounded error; it never falls back to a local model

#### Scenario: key never in output

- **When** a generation call is made and logged
- **Then** the log and error surfaces contain no key material

### Requirement: Grounded answers with exact citations

Answers SHALL be generated only from retrieved context and SHALL cite the supporting passage for every substantive claim, naming the exact file, section breadcrumb or code symbol/location. The generator SHALL refuse with the standard no-confidence sentence when the context does not cover the question.

#### Scenario: citation required

- **When** the model answers a question with context passages
- **Then** every substantive step carries an `[n]` marker resolving to a source in the structured sources list

#### Scenario: refusal on thin context

- **When** retrieved passages do not cover the question
- **Then** the answer is the standard no-confidence refusal, not a guess

#### Scenario: identifier grounding

- **When** the answer contains a backticked identifier absent from every context passage
- **Then** the corrective pass runs and the identifier is dropped or replaced by what the passages actually say

### Requirement: Egress and secret guard at every provider call

Every generation, retry, condensation, embedding and judge call SHALL pass the deny-by-default egress check with an explicit grant, and secrets SHALL be excluded from every payload regardless of content consent.

#### Scenario: unapproved cloud call refused

- **When** a call to a cloud provider has no matching grant
- **Then** it is refused before transmission

#### Scenario: secret-shaped payload refused

- **When** a payload contains configured secret material or a 64-hex credential shape
- **Then** the call is refused

### Requirement: Independent RAGAS judge

Evaluation judging SHALL use GLM-5.3-Flash (`opencode-go/glm-5.3-flash`), a different model from the DeepSeek generator. Self-judging SHALL be prohibited in gate runs.

#### Scenario: judge differs from generator

- **When** a gate evaluation runs
- **Then** its judge model id is GLM-5.3-Flash and differs from the generation model id

#### Scenario: judge identity recorded

- **When** results are written
- **Then** the artifact records judge provider/model, temperature and prompt version
