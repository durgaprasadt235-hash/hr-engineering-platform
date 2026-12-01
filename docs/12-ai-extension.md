# 12 Optional GenAI Extension

## Principle
AI is an independent extension, never a dependency for critical HR workflows. Deterministic workflow execution, approvals, and reconciliation run without any model.

## Implemented in this prototype
GET /api/ai/exception-summary: deterministic rule-based classification of open reconciliation exceptions (security, access, data_quality, payroll) with suggested actions. It is labeled rule-based; no LLM is called and nothing is executed automatically.

## Production path (designed, not built)
- HR policy Q&A with RAG over approved policy documents (document ingestion, embeddings, vector database, citations).
- Onboarding assistant for guided questions; workflow failure analysis; operational summaries; natural-language workflow drafting; intelligent exception classification; process recommendations.
- LangChain/LangGraph for agent orchestration; MCP servers for controlled, audited access to approved enterprise tools.

## Guardrails (hard rules)
- AI recommendations never independently execute sensitive employment decisions, modify employee records, or grant/revoke system access.
- Every AI-suggested change requires the same human authorization and approval path as a manual change, with full audit.
- PII minimization: prompts use the least employee data necessary; retrieval respects role-based access; outputs are logged for review.
- Failure of the AI extension never blocks lifecycle, integration, or reconciliation processing.
