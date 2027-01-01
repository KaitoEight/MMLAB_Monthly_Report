import {viDate} from '@/lib/research';

export type DuplicateCard={title:string;type:string;date:string;authors:string;venue:string;ranking:string;status:string;role:string;person:string};

function Side({heading,card}:{heading:string;card:DuplicateCard|null}){
 return <section><h2>{heading}</h2>{card?<><p className="mm-compare-title">{card.title}</p><p>{viDate(card.date)} · {card.person}</p>{card.venue&&<p>{[card.venue,card.ranking,card.status].filter(Boolean).join(' · ')}</p>}{card.authors&&<p>{card.authors}</p>}</>:<p>Bản này đã bị xóa.</p>}</section>;
}
/** The report already stored and the mail set aside because of its title, side by side. */
export default function DuplicateCompare({report,twin}:{report:DuplicateCard;twin:DuplicateCard|null}){
 return <div className="mm-compare"><Side heading="Bản đã có" card={twin}/><Side heading="Mail mới" card={report}/></div>;
}
