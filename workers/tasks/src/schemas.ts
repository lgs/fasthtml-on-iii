// JSON Schema contracts are also exported for offline contract validation.
export const str = (maxLength = 128) => ({ type: 'string' as const, minLength: 1, maxLength });
export const obj = (properties: Record<string, any>, required = Object.keys(properties)) => ({ type: 'object' as const, properties, required, additionalProperties: false });
export const safeInt = { type: 'integer' as const, minimum: 1, maximum: Number.MAX_SAFE_INTEGER };
export const errorSchema = obj({ ok: { const: false }, error: obj({ code: { enum: ['INVALID_ARGUMENT','UNAUTHENTICATED','NOT_FOUND','VERSION_CONFLICT','IDEMPOTENCY_CONFLICT','UNAVAILABLE'] }, message: str(512), retryable: { type: 'boolean' } }) });
export const taskSchema = obj({ id: str(), tenant_id: str(), title: str(200), done: { type: 'boolean' }, version: safeInt, created_at: str(64), updated_at: str(64) });
export const eventSchema = obj({ event_id: str(), tenant_id: str(), actor_user_id: str(), action: { enum: ['created','updated','deleted'] }, task: taskSchema, created_at: str(64), cursor: { type: 'string', pattern: '^[1-9][0-9]{0,15}$' } });
export const result = (properties: Record<string, any>) => ({ oneOf: [obj({ ok: { const: true }, ...properties }), errorSchema] });
const session = { session_id: str(512) };
const limit = { type: 'integer', minimum: 1, maximum: 200 };
export const commandResponse = result({ task: taskSchema, event_id: str(), event_cursor: { type:'string', pattern:'^[1-9][0-9]{0,15}$' } });
export const schemas = {
  create: obj({ ...session, title: str(200), idempotency_key: str() }),
  update: obj({ ...session, task_id: str(), done: { type:'boolean' }, expected_version: { ...safeInt, maximum: Number.MAX_SAFE_INTEGER - 1 }, command_id: str() }),
  delete_: obj({ ...session, task_id: str(), expected_version: { ...safeInt, maximum: Number.MAX_SAFE_INTEGER - 1 }, command_id: str() }),
  list: obj({ ...session, q: { type:'string', maxLength:200 }, status: { enum:['all','open','done'] }, limit, cursor: { anyOf:[str(2048),{type:'null'}] } }, ['session_id']),
  listResponse: result({ tasks:{ type:'array', items:taskSchema, maxItems:200 }, counts:obj({ total:{type:'integer',minimum:0}, open:{type:'integer',minimum:0}, done:{type:'integer',minimum:0} }), next_cursor:{anyOf:[str(2048),{type:'null'}]} }),
  events: obj({ ...session, after: { type:'string', pattern:'^(0|[1-9][0-9]{0,15})$' }, limit }, ['session_id']),
  eventsResponse: result({ events:{type:'array',items:eventSchema,maxItems:200}, next_cursor:{type:'string',pattern:'^(0|[1-9][0-9]{0,15})$'}, has_more:{type:'boolean'} }),
  dispatch: { type:'object' as const, description:'Internal cron/row-changed trigger envelope; contents ignored', additionalProperties:true },
  dispatchResponse: obj({ ok:{const:true}, claimed:{type:'integer',minimum:0,maximum:50}, published:{type:'integer',minimum:0,maximum:50} }),
};
