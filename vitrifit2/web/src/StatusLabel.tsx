/** One vocabulary for the state of data, results and figures. The label never replaces the specific reason beside it. */
export type Status = "draft"|"current"|"stale"|"withheld"|"exploratory";
const MEANING:Record<Status,string> = {
  draft:"Not saved, or changed since it was saved",
  current:"Saved and matches its source",
  stale:"The source or its selection changed after this was calculated",
  withheld:"No value is given. The reason is stated beside it",
  exploratory:"Uses unqualified inputs chosen by the researcher. Not a qualified result",
};
export default function StatusLabel({status}:{status:Status}) {
  return <span className={"status-label "+status} data-status={status} title={MEANING[status]}>{status[0].toUpperCase()+status.slice(1)}</span>;
}
export const statusMeanings=Object.entries(MEANING) as [Status,string][];
