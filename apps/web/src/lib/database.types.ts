
export type Json = string | number | boolean | null | { [key: string]: Json | undefined } | Json[]

export type Database = {
  
  "graphql_public": {
          Tables: {
            [_ in never]: never
          }
          Views: {
            [_ in never]: never
          }
          Functions: {
            "graphql":
{ Args: { "extensions"?: Json,"operationName"?: string,"query"?: string,"variables"?: Json }; Returns: Json
                           }
          }
          Enums: {
            [_ in never]: never
          }
          CompositeTypes: {
            [_ in never]: never
          }
        },"public": {
          Tables: {
            "app_settings": {
                  Row: {
                    "current_baseline_version_id": string | null,"default_cost_cap_per_video_usd": number,"default_piece_mix": NonNullable<Json>,"id": number,"share_link_days": number,"source_retention_days": number,"updated_at": string,"updated_by": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "current_baseline_version_id"?: string | null,"default_cost_cap_per_video_usd"?: number,"default_piece_mix"?: NonNullable<Json>,"id"?: number,"share_link_days"?: number,"source_retention_days"?: number,"updated_at"?: string,"updated_by"?: string | null
                  }
                  Update: {
                    "current_baseline_version_id"?: string | null,"default_cost_cap_per_video_usd"?: number,"default_piece_mix"?: NonNullable<Json>,"id"?: number,"share_link_days"?: number,"source_retention_days"?: number,"updated_at"?: string,"updated_by"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "app_settings_current_baseline_version_id_fkey"
      columns: ["current_baseline_version_id"]
isOneToOne: false
      referencedRelation: "baseline_spec_versions"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "app_settings_updated_by_fkey"
      columns: ["updated_by"]
isOneToOne: false
      referencedRelation: "profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"baseline_spec_versions": {
                  Row: {
                    "change_note": string,"created_at": string,"created_by": string,"id": string,"spec": NonNullable<Json>,"version": number
                  }
                  ComputedFields: never
                  Insert: {
                    "change_note": string,"created_at"?: string,"created_by": string,"id"?: string,"spec": NonNullable<Json>,"version": number
                  }
                  Update: {
                    "change_note"?: string,"created_at"?: string,"created_by"?: string,"id"?: string,"spec"?: NonNullable<Json>,"version"?: number
                  }
                  Relationships: [
                    {
      foreignKeyName: "baseline_spec_versions_created_by_fkey"
      columns: ["created_by"]
isOneToOne: false
      referencedRelation: "profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"brand_assets": {
                  Row: {
                    "archived_at": string | null,"client_id": string,"created_at": string,"id": string,"kind": Database["public"]['Enums']["asset_kind"],"metadata": NonNullable<Json>,"mime_type": string,"name": string,"size_bytes": number,"storage_key": string
                  }
                  ComputedFields: never
                  Insert: {
                    "archived_at"?: string | null,"client_id": string,"created_at"?: string,"id"?: string,"kind": Database["public"]['Enums']["asset_kind"],"metadata"?: NonNullable<Json>,"mime_type": string,"name": string,"size_bytes": number,"storage_key": string
                  }
                  Update: {
                    "archived_at"?: string | null,"client_id"?: string,"created_at"?: string,"id"?: string,"kind"?: Database["public"]['Enums']["asset_kind"],"metadata"?: NonNullable<Json>,"mime_type"?: string,"name"?: string,"size_bytes"?: number,"storage_key"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "brand_assets_client_id_fkey"
      columns: ["client_id"]
isOneToOne: false
      referencedRelation: "clients"
      referencedColumns: ["id"]
    }
                  ]
                },"client_assignments": {
                  Row: {
                    "client_id": string,"created_at": string,"created_by": string,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "client_id": string,"created_at"?: string,"created_by": string,"user_id": string
                  }
                  Update: {
                    "client_id"?: string,"created_at"?: string,"created_by"?: string,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "client_assignments_client_id_fkey"
      columns: ["client_id"]
isOneToOne: false
      referencedRelation: "clients"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "client_assignments_created_by_fkey"
      columns: ["created_by"]
isOneToOne: false
      referencedRelation: "profiles"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "client_assignments_user_id_fkey"
      columns: ["user_id"]
isOneToOne: false
      referencedRelation: "profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"client_profile_versions": {
                  Row: {
                    "change_note": string,"client_id": string,"created_at": string,"created_by": string,"edit_spec": NonNullable<Json>,"id": string,"source": string,"source_import_id": string | null,"source_rule_id": string | null,"version": number,"voice": NonNullable<Json>
                  }
                  ComputedFields: never
                  Insert: {
                    "change_note": string,"client_id": string,"created_at"?: string,"created_by": string,"edit_spec": NonNullable<Json>,"id"?: string,"source": string,"source_import_id"?: string | null,"source_rule_id"?: string | null,"version": number,"voice": NonNullable<Json>
                  }
                  Update: {
                    "change_note"?: string,"client_id"?: string,"created_at"?: string,"created_by"?: string,"edit_spec"?: NonNullable<Json>,"id"?: string,"source"?: string,"source_import_id"?: string | null,"source_rule_id"?: string | null,"version"?: number,"voice"?: NonNullable<Json>
                  }
                  Relationships: [
                    {
      foreignKeyName: "client_profile_versions_client_id_fkey"
      columns: ["client_id"]
isOneToOne: false
      referencedRelation: "clients"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "client_profile_versions_created_by_fkey"
      columns: ["created_by"]
isOneToOne: false
      referencedRelation: "profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"clients": {
                  Row: {
                    "archived_at": string | null,"blog_platform": string | null,"broll_enabled": boolean,"cost_cap_per_video_usd": number | null,"created_at": string,"current_profile_version_id": string | null,"id": string,"name": string,"output_language": string,"piece_mix": Json | null,"post_platforms": (string)[],"status": Database["public"]['Enums']["client_status"],"video_review_enabled": boolean
                  }
                  ComputedFields: never
                  Insert: {
                    "archived_at"?: string | null,"blog_platform"?: string | null,"broll_enabled"?: boolean,"cost_cap_per_video_usd"?: number | null,"created_at"?: string,"current_profile_version_id"?: string | null,"id"?: string,"name": string,"output_language"?: string,"piece_mix"?: Json | null,"post_platforms"?: (string)[],"status"?: Database["public"]['Enums']["client_status"],"video_review_enabled"?: boolean
                  }
                  Update: {
                    "archived_at"?: string | null,"blog_platform"?: string | null,"broll_enabled"?: boolean,"cost_cap_per_video_usd"?: number | null,"created_at"?: string,"current_profile_version_id"?: string | null,"id"?: string,"name"?: string,"output_language"?: string,"piece_mix"?: Json | null,"post_platforms"?: (string)[],"status"?: Database["public"]['Enums']["client_status"],"video_review_enabled"?: boolean
                  }
                  Relationships: [
                    {
      foreignKeyName: "clients_current_profile_version_fkey"
      columns: ["id","current_profile_version_id"]
isOneToOne: false
      referencedRelation: "client_profile_versions"
      referencedColumns: ["client_id","id"]
    }
                  ]
                },"profile_examples": {
                  Row: {
                    "client_id": string,"created_at": string,"created_by": string,"external_content": Json | null,"id": string,"note": string,"piece_type": Database["public"]['Enums']["piece_type"],"piece_version_id": string | null,"removed_at": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "client_id": string,"created_at"?: string,"created_by": string,"external_content"?: Json | null,"id"?: string,"note": string,"piece_type": Database["public"]['Enums']["piece_type"],"piece_version_id"?: string | null,"removed_at"?: string | null
                  }
                  Update: {
                    "client_id"?: string,"created_at"?: string,"created_by"?: string,"external_content"?: Json | null,"id"?: string,"note"?: string,"piece_type"?: Database["public"]['Enums']["piece_type"],"piece_version_id"?: string | null,"removed_at"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "profile_examples_client_id_fkey"
      columns: ["client_id"]
isOneToOne: false
      referencedRelation: "clients"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "profile_examples_created_by_fkey"
      columns: ["created_by"]
isOneToOne: false
      referencedRelation: "profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"profiles": {
                  Row: {
                    "created_at": string,"created_by": string | null,"email": string,"full_name": string,"id": string,"is_active": boolean,"role": Database["public"]['Enums']["user_role"]
                  }
                  ComputedFields: never
                  Insert: {
                    "created_at"?: string,"created_by"?: string | null,"email": string,"full_name": string,"id": string,"is_active"?: boolean,"role": Database["public"]['Enums']["user_role"]
                  }
                  Update: {
                    "created_at"?: string,"created_by"?: string | null,"email"?: string,"full_name"?: string,"id"?: string,"is_active"?: boolean,"role"?: Database["public"]['Enums']["user_role"]
                  }
                  Relationships: [
                    {
      foreignKeyName: "profiles_created_by_fkey"
      columns: ["created_by"]
isOneToOne: false
      referencedRelation: "profiles"
      referencedColumns: ["id"]
    }
                  ]
                }
          }
          Views: {
            [_ in never]: never
          }
          Functions: {
            "archive_client":
{ Args: { "p_id": string }; Returns: undefined
                           },
"restore_client":
{ Args: { "p_id": string }; Returns: undefined
                           },
"rollback_profile_version":
{ Args: { "p_note": string,"p_version_id": string }; Returns: string
                           },
"save_baseline_version":
{ Args: { "p_note": string,"p_spec": Json }; Returns: string
                           },
"save_profile_version":
{ Args: { "p_client_id": string,"p_edit_spec": Json,"p_note": string,"p_voice": Json }; Returns: string
                           },
"set_assignment":
{ Args: { "p_assigned": boolean,"p_client_id": string,"p_user_id": string }; Returns: undefined
                           },
"upsert_client":
{ Args: { "p_blog_platform": string,"p_broll_enabled": boolean,"p_cost_cap_per_video_usd": number,"p_id": string,"p_name": string,"p_output_language": string,"p_piece_mix": Json,"p_post_platforms": (string)[],"p_video_review_enabled": boolean }; Returns: string
                           }
          }
          Enums: {
            "asset_kind": "logo"|"font"|"music"|"sfx"|"intro"|"outro"|"end_card_template"|"carousel_template"|"quote_template"|"broll"|"image","client_status": "active"|"archived","piece_type": "clip"|"carousel"|"post"|"blog"|"newsletter"|"quote","user_role": "admin"|"operator"|"video_reviewer"
          }
          CompositeTypes: {
            [_ in never]: never
          }
        }
}

type DatabaseWithoutInternals = Omit<Database, '__InternalSupabase'>

type DefaultSchema = DatabaseWithoutInternals[Extract<keyof Database, "public">]

export type Tables<
  DefaultSchemaTableNameOrOptions extends
    | keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
        DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])
    : never = never
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
      DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])[TableName] extends {
      Row: infer R
    }
    ? R
    : never
  : DefaultSchemaTableNameOrOptions extends keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
  ? (DefaultSchema["Tables"] & DefaultSchema["Views"])[DefaultSchemaTableNameOrOptions] extends {
      Row: infer R
    }
    ? R
    : never
  : never

export type TablesInsert<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never = never
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Insert: infer I
    }
    ? I
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
  ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
      Insert: infer I
    }
    ? I
    : never
  : never

export type TablesUpdate<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never = never
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Update: infer U
    }
    ? U
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
  ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
      Update: infer U
    }
    ? U
    : never
  : never

export type Enums<
  DefaultSchemaEnumNameOrOptions extends
    | keyof DefaultSchema["Enums"]
    | { schema: keyof DatabaseWithoutInternals },
  EnumName extends DefaultSchemaEnumNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"]
    : never = never
> = DefaultSchemaEnumNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"][EnumName]
  : DefaultSchemaEnumNameOrOptions extends keyof DefaultSchema["Enums"]
  ? DefaultSchema["Enums"][DefaultSchemaEnumNameOrOptions]
  : never

export type CompositeTypes<
  PublicCompositeTypeNameOrOptions extends
    | keyof DefaultSchema["CompositeTypes"]
    | { schema: keyof DatabaseWithoutInternals },
  CompositeTypeName extends PublicCompositeTypeNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"]
    : never = never
> = PublicCompositeTypeNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"][CompositeTypeName]
  : PublicCompositeTypeNameOrOptions extends keyof DefaultSchema["CompositeTypes"]
  ? DefaultSchema["CompositeTypes"][PublicCompositeTypeNameOrOptions]
  : never

export const Constants = {
  "graphql_public": {
          Enums: {
            
          }
        },"public": {
          Enums: {
            "asset_kind": ["logo", "font", "music", "sfx", "intro", "outro", "end_card_template", "carousel_template", "quote_template", "broll", "image"],"client_status": ["active", "archived"],"piece_type": ["clip", "carousel", "post", "blog", "newsletter", "quote"],"user_role": ["admin", "operator", "video_reviewer"]
          }
        }
} as const
