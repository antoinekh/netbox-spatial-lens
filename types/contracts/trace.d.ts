/* Written by make js-contracts from netbox_spatial_lens/tests/contracts/: change the schema, then run it. */

/**
 * The answer of the trace view trace/<type>/<id>/, read by the rack panel; built in views.TraceView from tracing.Trace.
 */
export interface Trace {
  origin: TraceEnd;
  complete: boolean;
  reaches: string;
  hops: TraceHop[];
}
export interface TraceEnd {
  label: string;
  device: string;
}
/**
 * One step: what it leaves, over which cable, what it reaches. Ids are null where the reader may not view the object.
 */
export interface TraceHop {
  index: number;
  from: TraceEnd;
  to: TraceEnd;
  cable: {
    label: string;
    id: number | null;
  };
  device_id: number | null;
  rack_id: number | null;
  rack: string;
  kind: string;
}
