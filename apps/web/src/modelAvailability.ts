// Status copy is intentionally distinct from static scan success/failure.
export function isModelAvailabilityError(code:string){
  return ["model_unavailable","invalid_model","demo_model_disabled"].includes(code);
}

export function modelAvailability(reason?:string){
  switch(reason){
    case "invalid_model":
      return {title:"Model needs attention",subtitle:"Artifact validation failed",badge:"Invalid artifact",detail:"Select a valid model JSON produced by the offline training workflow."};
    case "demo_model_disabled":
      return {title:"Demo model disabled",subtitle:"Explicit opt-in required",badge:"Disabled",detail:"Enable the synthetic model only for a local demonstration, or select a manually trained model."};
    case "model_unavailable":
      return {title:"Model not configured",subtitle:"Ready for offline training",badge:"Setup needed",detail:"Train or select a local model artifact to enable advisory scores."};
    default:
      return {title:"Model unavailable",subtitle:"Check model configuration",badge:"Unavailable",detail:"Review the model configuration in ML Lab."};
  }
}
