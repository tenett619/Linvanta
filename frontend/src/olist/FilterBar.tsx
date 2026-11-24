import { useEffect, useState } from 'react';
import { fetchOlist, type Filters, type Options, type SellerOption } from './api';

export function FilterBar({options, onApply}: {options: Options; onApply: (filters: Filters) => void}) {
  const [draft, setDraft] = useState<Filters>({});
  const [prefix, setPrefix] = useState('');
  const [sellerOptions, setSellerOptions] = useState<SellerOption[]>(options.sellers);
  const [searchStatus, setSearchStatus] = useState('');
  const change = (key: keyof Filters, value: string) => setDraft(current => ({
    ...current, [key]: value, ...(key === 'seller_state' ? {seller_id: ''} : {}),
  }));

  useEffect(() => {
    const search = prefix.trim().toLowerCase();
    if (search && !/^[0-9a-f]{2,32}$/.test(search)) {
      setSellerOptions([]);
      setSearchStatus('Enter at least two hexadecimal characters.');
      return;
    }
    const controller = new AbortController();
    setSearchStatus('Loading sellers…');
    setSellerOptions([]);
    const timer = window.setTimeout(() => {
      fetchOlist<Options>('filters', {seller_prefix: search, seller_state: draft.seller_state}, controller.signal)
        .then(data => {
          if (controller.signal.aborted) return;
          setSellerOptions(data.sellers);
          setSearchStatus(data.sellers.length ? '' : 'No sellers match.');
        })
        .catch(() => {
          if (!controller.signal.aborted) setSearchStatus('Seller search is unavailable. Try again.');
        });
    }, 180);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [prefix, draft.seller_state]);

  const selectedSeller = draft.seller_id && !sellerOptions.some(seller => seller.seller_id === draft.seller_id)
    ? draft.seller_id : null;

  return <form className="panel olist-filters" onSubmit={event => {event.preventDefault(); onApply(draft);}}>
    <fieldset>
      <label>Purchase date from<input type="date" value={draft.date_from ?? ''}
        min={options.date_range.start ?? undefined} max={draft.date_to || options.date_range.end || undefined}
        onChange={e => change('date_from', e.target.value)} /></label>
      <label>Purchase date to<input type="date" value={draft.date_to ?? ''}
        min={draft.date_from || options.date_range.start || undefined} max={options.date_range.end ?? undefined}
        onChange={e => change('date_to', e.target.value)} /></label>
      <label>Customer state<select value={draft.customer_state ?? ''} onChange={e => change('customer_state', e.target.value)}>
        <option value="">All states</option>{options.customer_states.map(state => <option key={state}>{state}</option>)}
      </select></label>
      <label>Seller state<select value={draft.seller_state ?? ''} onChange={e => change('seller_state', e.target.value)}>
        <option value="">All states</option>{options.seller_states.map(state => <option key={state}>{state}</option>)}
      </select></label>
      <label>Order status<select value={draft.order_status ?? ''} onChange={e => change('order_status', e.target.value)}>
        <option value="">All statuses</option>{options.order_statuses.map(status => <option key={status}>{status}</option>)}
      </select></label>
      <label>Find seller by ID<input type="search" value={prefix} placeholder="Enter an ID prefix"
        maxLength={32} onChange={e => setPrefix(e.target.value)} aria-describedby="olist-seller-search" /></label>
      <label>Seller<select value={draft.seller_id ?? ''} onChange={e => change('seller_id', e.target.value)}>
        <option value="">All sellers</option>
        {selectedSeller && <option value={selectedSeller}>{selectedSeller}</option>}
        {sellerOptions.map(seller => <option key={seller.seller_id} value={seller.seller_id}>{seller.seller_id} ({seller.state})</option>)}
      </select></label>
      <div className="olist-actions">
        <button type="submit">Apply filters</button>
        <button type="button" className="olist-secondary" onClick={() => {setDraft({}); setPrefix(''); onApply({});}}>Reset</button>
      </div>
    </fieldset>
    <p id="olist-seller-search" className="muted" role="status">{searchStatus || 'Seller search shows up to 25 matches.'}</p>
  </form>;
}
