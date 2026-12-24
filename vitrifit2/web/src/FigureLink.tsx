/** The saved figure that an unsaved one belongs to, while its record has not been read. */
export type Link={id:string;name?:string;state:"reading"|"failed"|"missing";text?:string};
const named=(l:Link)=>"“"+(l.name||l.id.slice(0,8))+"”";
export const linkText=(l:Link)=>"Unsaved changes of "+named(l)+" · "+l.id.slice(0,8)+" · "+(l.state==="reading"?"reading the saved figure":l.state==="failed"?"saved figure not read":"saved figure not found")+". Changes are kept in this browser.";

export function LinkNote({link,retry,detach}:{link:Link;retry:()=>void;detach:()=>void}) {
  const again=<button className="link-button" onClick={retry}>Try again</button>;
  if(link.state==="reading")return <p className="fs-status" role="status">Reading the saved figure {named(link)}. You can go on editing. {again}</p>;
  if(link.state==="failed")return <p className="warning" role="alert">The saved figure {named(link)} could not be read: {link.text?.replace(/[.\s]*$/,"")}. Your changes are kept and still belong to it. Saving waits until it can be read. {again}</p>;
  return <p className="warning" role="alert">The saved figure {named(link)} is no longer in the Research Library. Your changes are kept here. {again}{" "}
    <button className="link-button" onClick={detach}>Keep as a new figure</button></p>;
}
