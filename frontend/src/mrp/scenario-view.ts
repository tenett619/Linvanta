export type ScenarioChoice = {name:string;service_level:string;demand_multiplier:string;delay_days:number;suppliers:string[];components:string[]};
export type ScenarioRef = {name:string;calculation_id:string};
export type MaterialEvidence = {sku:string;week:string;uom:string;warehouse:string;gross_requirements:string;scheduled_receipts:string;opening_available:string;safety_stock:string;planned_order_receipts:string;projected_balance:string;firm_only_balance:string;planned_order_release_date:string|null};
export type Attribution = {weekly:{sku:string;week:string;uom:string;baseline:MaterialEvidence;scenario:MaterialEvidence;incremental_procurement:string;drivers:string[];later_confirmed_supply_ids?:string[]}[];by_sku:{sku:string;uom:string;gross_additions:string;gross_reductions:string;net_increment:string;timing_reallocation:string}[];by_uom:Record<string,Record<string,string>>};
export type ScenarioResult = {
 calculation_id:string;scenario:ScenarioChoice;
 summary:{planned_production:string;integrated_procurement_by_uom:Record<string,string>;baseline_procurement_by_uom:Record<string,string>;incremental_procurement_by_uom:Record<string,string>;gross_by_uom:Record<string,string>;ending_projected_inventory_by_uom:Record<string,string>;critical_components:number;shortage_components:number;shortage_periods:number;reserve_net_requirement_periods:number;overdue_order_releases:number;earliest_projected_shortage:string|null};
 attribution:Attribution;versus_reference:Attribution;
 policies:{sku:string;available:boolean;reason:string|null;uom:string;values:{safety_stock:string|null;reorder_point:string|null;target_stock:string|null;lead_days:string|null;lead_samples:number;method:string;supplier:string|null;demand_samples:number}|null}[];
 lead_risks:{sku:string;classification:string;required_material_date:string;planned_receipt_date:string;average_lead_days:string|null;lead_samples:number;planned_release_date:string;planning_as_of_date:string;overdue_days:number;earliest_feasible_new_receipt:string;reason:string;firm_only_balance:string}[];
 integrated:{demand_and_production:{sku:string;week:string;effective_demand:string;planned_production:string}[]};
 demand_evidence:{sku:string;week:string;original_forecast:string;stressed_forecast:string;confirmed:string;delivered:string;backlog:string}[];
 supply_evidence:{id:string;sku:string;source_kind:string;original_due:string;scenario_due:string;outstanding:string;delay_applied_days:number;original_overdue:boolean}[];
 warnings:string[];assumptions:string[];
};
export type Analysis = {
 calculation_id:string;reference:string;requested:ScenarioRef[];
 sensitivity:Record<string,ScenarioRef[]>;results:Record<string,ScenarioResult>;
 planning_context:{start_date:string;as_of_date:string;classification:string;horizon_weeks:number;lookback_weeks:number;approaching_release_days:number;forecast_data_cutoff:string|null;weekly_buckets:string};
 forecast:{status:string;availability:string;generated_at?:null};
 source:{dataset:string;dataset_hash:string};assumptions:string[];
};
export function filterAttribution(rows:Attribution['weekly'],sku:string,week:string,onlyChanged:boolean) {
 return rows.filter(r=>(!sku||r.sku===sku)&&(!week||r.week===week)&&(!onlyChanged||Number(r.incremental_procurement)!==0));
}
export function parseIdentities(value:string) {return value.split(',').map(s=>s.trim()).filter(Boolean);}
export const initialScenarios:ScenarioChoice[]=[
 {name:'A · reference',service_level:'.95',demand_multiplier:'1',delay_days:0,suppliers:[],components:[]},
 {name:'B · combined stress',service_level:'.99',demand_multiplier:'1.10',delay_days:7,suppliers:[],components:[]},
 {name:'C · lower buffer',service_level:'.90',demand_multiplier:'.90',delay_days:0,suppliers:[],components:[]},
];
