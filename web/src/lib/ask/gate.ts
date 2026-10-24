// Admission control for model calls: concurrency, queue depth, per-minute budget. Used by ask.ts alone.

export type GateOptions = {
  concurrent: number;
  waiting: number;
  perMinute: number;
  /** Clock in milliseconds, injectable for tests (default Date.now). */
  now?: () => number;
};

export class Gate {
  constructor(readonly options: GateOptions) {}

  /** Runs `fn` when a slot is free. Resolves { busy: seconds-until-a-retry-may-succeed } without
   *  running when the queue is full or the minute's budget is spent. A waiting call whose `signal`
   *  aborts leaves the queue and rejects with the abort reason. The slot is released only after
   *  `fn` settles (finally). */
  run<T>(fn: () => Promise<T>, signal?: AbortSignal): Promise<{ ran: T } | { busy: number }> {
    throw new Error("not implemented");
  }
}
