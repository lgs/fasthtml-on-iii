const str = (maxLength=128) => ({type:'string' as const,minLength:1,maxLength});
const obj = (properties:Record<string,any>,required=Object.keys(properties)) => ({type:'object' as const,properties,required,additionalProperties:false});
const nullableString = {anyOf:[str(2048),{type:'null'}]};
export const schemas = {
 record:obj({event_id:str()}), recordResponse:obj({ok:{const:true},event_id:str()}),
 list:obj({session_id:str(512),limit:{type:'integer',minimum:1,maximum:200},cursor:nullableString},['session_id']),
 listResponse:{oneOf:[obj({ok:{const:true},events:{type:'array',maxItems:200,items:obj({id:str(),tenant_id:str(),action:str(),task_id:{anyOf:[str(),{type:'null'}]},payload_json:{type:'string'},created_at:str(64),actor_user_id:str(),event_seq:{anyOf:[{type:'integer',minimum:1,maximum:Number.MAX_SAFE_INTEGER},{type:'null'}]}})},next_cursor:nullableString}),obj({ok:{const:false},error:obj({code:{enum:['INVALID_ARGUMENT','UNAUTHENTICATED','UNAVAILABLE']},message:str(512),retryable:{type:'boolean'}})})]},
};
